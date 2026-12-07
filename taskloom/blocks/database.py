"""Database blocks."""

from __future__ import annotations

import re
import time

from .. import failkind, jdbc
from ..block import Block, fields, ports
from ..params import to_qmark
from ..rounds import in_words
from ..table import Table

# The first word of a query that only reads (after its comments); a WITH reads only without these in it.
_READS = {"select", "with", "values", "show", "describe", "explain"}
_WRITES = re.compile(r"\b(insert|update|delete|merge)\b", re.I)
# Vendor codes of a wrong password or a locked account where the SQLState class is not 28: Oracle's ORA-01017, H2's
# and MySQL's 28000, SQL Server's 18456.
_LOGIN_CODES = {1017, 28000, 18456}


def _refused(error) -> str | None:
    """Why another try of the query cannot help when the database refused it so (a java.sql.SQLException's SQLState
    class or vendor code); None for any other error."""
    if not hasattr(error, "getSQLState"):
        return None
    state = str(error.getSQLState() or "")
    if state.startswith("28") or int(error.getErrorCode()) in _LOGIN_CODES:
        return "a wrong password or a locked account"
    return "the database refused the query as wrong" if state.startswith("42") else None


def _marked(error, kind: str, why: str, outcome: str | None = None):
    """`error` with its kind and outcome (failkind). A Java exception takes no mark of its own: a RuntimeError telling
    it, raised from it, takes it instead."""
    if hasattr(error, "getStackTrace"):  # (java.lang.Throwable's)
        wrapped = RuntimeError(str(error))
        wrapped.__cause__ = error
        error = wrapped
    return failkind.mark(error, kind, why, outcome=outcome)


def _first_word(sql: str | None) -> tuple[str, str]:
    """(a query's first word, in lower case; the query without its comments)."""
    sql = re.sub(r"--[^\n]*|/\*.*?\*/", " ", sql or "", flags=re.S)
    return re.match(r"\W*(\w*)", sql).group(1).lower(), sql


class RunQuery(Block):
    type_id = "db.run_query"
    title = "Run Query"
    description = 'Runs a SQL query on your database and gives you the result as a table. Big results are saved to disk bit by bit, so they never fill your memory.'
    category = "Database"
    inputs = {"params": ports.Any(required=False)}
    outputs = {"result": ports.Table()}
    config = {
        "connection": fields.Connection(kind="jdbc", help="The database to query: one of your JDBC connections "
                                                          "(Tools > Connections)"),
        "sql": fields.Code("sql", help="Use :name for parameters, e.g. where day_key = :day_key",
                           examples=["select * from sales where day_key = :day_key",
                                     "select region, count(*) as orders from orders group by region",
                                     "select * from customers where region in (:regions)"]),
        "chunk_size": fields.Int(default=50_000, minimum=1, help="Rows fetched and written per chunk",
                                 examples=["50000", "10000", "200000"]),
    }
    # Only comments (no {name} in them: runs would fill it in): as it is, "SQL is required".
    new_config = {"sql": """\
-- Lines starting with -- are notes, sent with the query: no need to delete them.
-- Write the query this block runs on the database of its Connection:
--   select region, count(*) as orders from orders group by region
--
-- Parameters: :name is the value of the flow parameter called name, or of
-- the key name of the dict connected to the params input (that one wins):
--   select * from sales where sale_date = :day
--
-- A list gives one value per item:
--   select * from customers where region in (:regions)
--
-- What goes out: result, the rows the query gives, as a table."""}
    # On its Timeout the query is cancelled at the database, and its connection closed 10 s later if it goes on
    # (jdbc._watch): the block gets that long to end, and is not tried again if it still has not.
    stop_seconds = jdbc.CANCEL_GRACE + 2
    still_running = "its query may still be running at the database"
    timeout_from_query = True  # (logging in has the connection's login limit: RL-12)

    def timed_out(self, seconds: float) -> str:
        return f"the query ran past its Timeout of {in_words(seconds)} and was cancelled"

    @classmethod
    def changes_outside(cls, config) -> bool:
        first, sql = _first_word(config["sql"])
        return first not in _READS or first == "with" and _WRITES.search(sql) is not None

    def run(self, ctx, params=None):
        if params is not None and not isinstance(params, dict):
            raise TypeError(f"input 'params' must be a dict of name -> value, got {type(params).__name__}")
        values = {**ctx.params, **(params or {})}
        sql, names = to_qmark(self.config.sql.strip().rstrip(";"), values)
        missing = [n for n in names if n not in values]
        if missing:
            raise KeyError(f"no value for bind parameter(s): {', '.join(':' + n for n in missing)}")
        args = [a for n in names for a in (values[n] if isinstance(values[n], list) else [values[n]])]
        out = ctx.new_path("result.parquet")
        settings = ctx.connection(self.config.connection)
        try:
            conn = jdbc.connect(settings, jdbc.all_jars(ctx.home.connections()), ctx.home.settings()["java_home"],
                                self.config.connection)
        except Exception as e:  # nothing was sent yet; a wrong password can never work
            why = _refused(e)
            raise _marked(e, failkind.NEVER if why else failkind.UNSENT, why or "")
        try:
            ctx.check_cancelled()  # told to stop while it logged in: nothing is sent, and the connection is closed
            if self.changes_outside(vars(self.config)):
                ctx.began_sending(f"the {_first_word(self.config.sql)[0].upper()} on {self.config.connection} "
                                  "may already have run")
            ctx.sending_query(self.title, sql, names, values)
            ctx.query_sent = time.monotonic()  # its Timeout counts from now
            rows = jdbc.query_to_parquet(conn, sql, args, out, self.config.chunk_size, ctx)
        except Exception as e:
            if why := _refused(e):  # (refused so, the query did nothing)
                raise _marked(e, failkind.NEVER, why, failkind.NOTHING_DONE)
            raise
        finally:
            conn.close()
        ctx.log(f"query returned {rows:,} rows")
        return {"result": Table(out)}
