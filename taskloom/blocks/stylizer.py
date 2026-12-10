"""Table Stylizer (reports.table_stylizer): a table as HTML for an email, styled by its settings and rules.

So far only its settings: a flow file holding them loads and saves, and the block gives the table as plain report
tables are written, with none of them applied."""

from __future__ import annotations

from ..block import Block, fields, ports
from .reports import to_html

# The settings below take no {{placeholders}}, so Validate sees every value.
_FIRST_ROWS = fields.Int(required=False, minimum=1, label="Only the first N rows", help=(
    "Show only this many rows, the first ones, with a note saying how many there are (empty: every row)."),
    examples=["50", "100", "500"])
_EMPTY_TEXT = fields.Text(default="no rows", label="If the table is empty, show", help=(
    "The text shown in place of the rows when the table has none."), examples=["no rows", "Nothing to report today"])
_FIRST_ROWS.template = _EMPTY_TEXT.template = False


class TableStylizer(Block):
    type_id = "reports.table_stylizer"
    title = "Table Stylizer"
    description = ("Gives a table as HTML for an email, styled as you set it: fonts, colours, padding and borders for "
                   "the whole table, the header row, the body, the stripes and each column; number formats; and rules "
                   "that style cells or rows by their values. HTML Template and Send Email show it as a table.")
    category = "Reports"
    inputs = {"table": ports.Table()}
    outputs = {"html": ports.Any()}
    config = {
        "table": fields.Field(default={}, help=(
            "The look of the whole table: text, alignment, padding, borders, width and position (empty: Taskloom's "
            "own table look)."), examples=["{size: 15, borders: grid}", "{width: full, position: center}"]),
        "header": fields.Field(default={}, help="The look of the header row (empty: as the whole table's).",
                               examples=["{fill: '#2c5d8f', color: '#ffffff', bold: true}", "{case: upper}"]),
        "body": fields.Field(default={}, help="The look of the body's rows (empty: as the whole table's).",
                             examples=["{size: 13, valign: top}", "{padding_top: 8, padding_bottom: 8}"]),
        "stripes": fields.Field(default={}, help=(
            "The fill of the 2nd, 4th, 6th... body rows (empty: Taskloom's own stripes)."),
            examples=["{fill: '#f3f6f9'}", "{fill: none}"]),
        "columns": fields.Field(default={}, help=(
            "Each column's look, header text, width, wrap and number format, by its name in the data."),
            examples=["{total: {number: {format: currency, decimals: 2}}}", "{note: {wrap: one_line}}"]),
        "order": fields.Field(default=[], help=(
            "The columns' order, by their names in the data; columns left out follow in the table's order."),
            examples=["[region, total]"]),
        "rules": fields.Field(default=[], help=(
            "Rules that style cells or whole rows whose values meet a condition; the lower rule wins."),
            examples=["[{columns: [total], kind: above, a: 100, fill: '#c6efce'}]"]),
        "first_rows": _FIRST_ROWS,
        "empty_text": _EMPTY_TEXT,
    }

    def run(self, ctx, table):
        return {"html": to_html(table)}  # (none of its settings applied yet)
