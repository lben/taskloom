# Taskloom

Build automations by connecting blocks instead of writing a script each time: run and
save queries, schedule them, retry with backoff, move files to servers, watch and
restart remote apps, build reports and email them.

Runs on Windows and Linux without admin/root rights.

**Status:** milestones 1–5 — the engine, the visual editor, scheduling, server blocks,
reports and email, and packaged builds. See [docs/DESIGN.md](https://github.com/lben/taskloom/blob/main/docs/DESIGN.md).

## Install

**Windows (no Python needed):** download `taskloom-windows-amd64.zip` from the
[releases](https://github.com/lben/taskloom/releases) (or the latest build's artifacts),
unzip it anywhere you can write (no admin needed) and run `taskloomw.exe` for the
editor. `taskloom.exe` is the command line (`taskloom.exe run flow.yaml`). Newer versions
install from the editor: **Help → Check for updates…** (see Updates on Windows).

**Linux server (no root, no system Python needed):** the runner is
`taskloom-runner-linux-x86_64.tar.gz`. It runs on Linux with glibc 2.28 or newer
(for example AlmaLinux or Rocky 8+, Ubuntu 20.04+, Debian 10+). Install it with the `examples/deploy-runner.yaml` flow from your PC,
or by hand: copy it to the server, `tar -xzf` it in your home folder and run
`~/taskloom/taskloom scheduler --headless`.

Teammates who only need to run a flow get the same zip plus the flow file.

**From source** (Python 3.11+):

```
pip install .
taskloom validate examples/daily-sales-report.yaml
taskloom run examples/daily-sales-report.yaml --param day=2026-10-02
```

**Build the packages yourself** (e.g. through your company's package mirror):

```
pip install . pyinstaller
python packaging/build.py             # editor + runner, for this OS
python packaging/build.py --headless  # runner only, for servers
python packaging/smoke.py dist/taskloom
```

Packaged builds include Python and all libraries; a Python Code block can import any of
them (polars, duckdb, pyarrow, matplotlib, …) but not packages you install separately.

The example reads `examples/data/sales.csv`, totals the previous business day with
DuckDB SQL and writes `examples/out/sales_<day>.csv`.

## The editor

```
taskloom editor examples/daily-sales-report.yaml
```

- Drag blocks from the tree on the left onto the canvas (or double-click them); drag
  from an output port (right side of a block) to an input port (left side) to connect.
  Hover over a block to see what it does. Each block shows its icon left of its name, on its
  group's colour (blocks of your own: a puzzle piece).
- **Documentation in the editor:** rest the mouse on any row of the Properties tab for a card
  with what it is for, examples of what it takes, and **Learn more ›**, which opens that row's
  entry in **Help → Documentation** (F1): a column at the right of the window, next to the
  canvas and Properties, with this guide and a reference of every block and setting (your own
  blocks too), and Back, Forward and Contents. Drag its edge to resize it, or float it.
- **Theme:** Tools → Settings → **Theme** is **System** (the default: light or dark as your
  operating system is, also when it switches while the editor is open), **Light** or **Dark**
  (colours like those of JetBrains' dark theme). It applies at once to the whole editor and is
  kept in `editor.ini`, not in `settings.yaml`. Under it, **Table look** sets the look of every
  table Taskloom writes on this computer (see Reports and email, Table look).
- **Zoom** with the mouse wheel or the control at the top right of the canvas: it shows the
  zoom, and **+** and **−** zoom in and out by the step between them (5% by default, change
  it with its arrows), from 20% to 300%. Or click the zoom, type one (`150` or `150%`) and
  press Enter. **Fit**, right of them, shows the whole flow: at 100%, or smaller where it does
  not fit. Over a narrow canvas the control has two rows: **+**, the step and **−** are under
  the others.
- **Move the canvas:** click the **hand** left of the zoom and drag with the left mouse
  button, from anywhere: the canvas moves and nothing in the flow changes. Click the hand
  again to select and move blocks as before; it is off when a flow opens. Dragging with the
  middle mouse button moves the canvas with the hand on or off.
- **Where you left it:** each flow opens with the zoom and at the place you left it, also after
  Taskloom is restarted or updated (kept in `editor.ini` for the 200 flows you closed last). A
  flow you never opened, or whose place shows nothing of it now, opens showing the whole flow.
- **Zoom a pane:** **Ctrl +** (or Ctrl =) and **Ctrl -** (Cmd on macOS, also with the number
  pad's keys) make the pane under the mouse pointer bigger or smaller, wherever you are
  typing, and **Ctrl 0** puts it back to its normal size: a code box, the Log, Data preview,
  Run history, the Blocks list, the documentation or the canvas (by the zoom's step). Over a
  text pane, Ctrl and the mouse wheel do the same. Each kind of pane keeps its size in
  `editor.ini`; the canvas keeps its zoom and place for each flow, too. Pictures and Mermaid
  drawings in the Log keep their size when you zoom it: only its text grows or shrinks.
- **Copy and paste** (Ctrl+C, Ctrl+V or the Edit menu) the selected blocks and texts, in the
  same flow or into another one, at any zoom: the copies keep their layout and land where you
  are working. With the mouse pointer on the canvas, Ctrl+V puts their top-left corner at the
  pointer; right-click an empty spot → **Paste** puts it at that spot; otherwise (Edit →
  Paste clicked, or the pointer on a panel) they go in the middle of the visible canvas.
  Pasted again at the same place, they go 40 px right and down of the copies already there,
  so none is hidden under another; likewise while a pasted text would be under a block, or a
  pasted block wholly over a text (texts are drawn behind blocks); if that takes them out
  of view, the canvas scrolls to show them. The copies get new names and are selected, to
  move them; Undo takes the whole paste back.
- Two kinds of connectors: **circles carry data** (an output into an input), **diamonds set
  the order**. Every block but a start block has a **run after** diamond input: connect any
  output of another block (or a start block's `start`) to it and the block waits for that
  output without using its value, to run blocks one after another even when no data passes
  between them. Only If, Python Code and reusable blocks also have a **done** diamond output,
  which fires when the block succeeded, even if it produced none of its other outputs. A
  block with data inputs also waits for its data. You can use both lines between two blocks;
  each has its own purpose.
- **A value typed into an input:** an input circle with no line can hold a value of its own.
  Double-click it, or right-click it → **Set value…**: a small box beside it takes the type
  (text, int, float, bool, date, datetime or list, as for flow parameters) and the value.
  Enter keeps it. Esc (wherever you are typing in the window) or a click on the canvas closes
  the box and leaves everything as it was. A value that does not fit its type (`1,5` as an int)
  is not kept: the box says why. The box stays beside its input while you zoom or move the
  canvas or the block, and hides while the input is out of view. A list is its items with
  commas between them (`a, b`). The block shows the value right of the input's name (shortened
  with "…" when it does not fit, whole on hover), and Properties shows the same value under
  **Input values**, where you can change it too. Right-click the input → **Clear value**
  removes it; an empty text is a value. Connecting a line to the input removes its value in
  one step, which one Undo takes back. Inputs that take a table, that collect many lines
  (Send Email's body and attachments, HTML Template's data, Merger's lines) or that expect a
  dictionary (Run Query's params, Statistics' extra), the Loop's result and run after
  diamonds take no value, and their menu says why. At a run the block gets the value as
  if a line brought it, with its type (an int arrives as a number), and `{{name}}` in a text
  or in a list item is filled once, like in any setting (see *Flows*). A value does not make
  a block run: in a flow with start blocks, a line from one still has to lead to it. The box
  takes one line: a text with line breaks is written in the flow file.
- **Start blocks** say how a flow starts. Connect their `start` output to the **run
  after** diamond of the first block:
  - **Manual Start**: the flow runs when you press **Run now** (F5), or right-click the
    block → **Run the flow from here** (with several, only what follows that one runs).
    In a flow with several Manual Starts, Run now asks which one to start, or **All of
    them**, offering first the one you chose last time in that flow.
  - **Schedule**: the flow runs by itself at the times you set (the scheduler service
    runs it, see Schedules); under the block, a countdown to its next run. Set the times in Properties →
    **When**: repeating (every few minutes or hours from when the scheduler service picks it
    up, or on the clock: every hour, day, weekday, chosen days, month, or a cron line) or one
    time (a date and time), with the next runs shown. Right-click it →
    **Run the flow now, as if its time had come** to try it. Saving a flow
    with a Schedule block schedules it (a copy made with Save as… once you tick **Active**
    in it). The scheduler service runs the saved file: while a
    scheduled flow has unsaved changes, its tab and Schedule blocks say so.
  A flow starts from its start blocks: a new flow comes with a Manual Start, and Run now
  offers to add one to a flow without (connected to its first blocks). A flow can have
  both kinds. A run includes the blocks after the start block that started it, the blocks
  whose data those need, and the error handlers of all of them; **a block connected to no
  start block does not run**, which is how to switch one off: it says **off · not connected
  to a start block** under it. A skipped block says why.
- **A run is checked for the blocks it takes part in.** A problem in a block that does not
  take part in it (an off block, or a block only another start block's line reaches), e.g.
  an If without its Condition or an input left unconnected, does not stop the run: its Log
  shows a warning naming the block and the problem, and saying it does not take part in this
  run. A run that block takes part in is refused, as are all runs for a problem with the
  flow's connections, parameters or settings, or a loop through a block that takes part.
  **Validate** (F7), `taskloom validate` and `taskloom check` list every problem: those of
  an off block as warnings that say it is off.
- **Lines:** the blocks a start block's runs take part in are its line. A flow can have
  several lines, each from its own start block, and they run independently: a run of one
  line reports only its own blocks, and never clears, overwrites, skips or stops another
  line's blocks, whether it succeeds or fails. One start block can start several lines
  (connected to several first blocks): one run runs them all, and a failure in one does not
  stop the others. A block both lines connect into runs in either line's runs. On the
  canvas each block shows its result from the latest run it took part in, so a block shared
  by two lines shows the most recent one.
- Select a block to edit its properties, retry and timeout; the **Parameters** tab
  previews parameter values on any day; **Flow** sets the name (a new flow takes its file's
  name when you first save it) and calendar. Selecting a block or a text shows its
  Properties; an edit on Parameters or Flow stays on that tab, and what is selected stays
  selected.
- Some settings are only for some choices of another setting: Properties shows them only
  then, and shows or hides them at once when you change that choice. A value left in a
  setting that is not shown stays in the flow file, but runs do not use it. Help >
  Documentation says which choices each such setting is for.
- **Ask User** asks you a question when you run the flow from the editor. Its **Kind** is
  what it takes: `text`; `number` (the question box takes only a number: for anything else
  it says to type one and keeps asking; the answer is a whole number such as 7, or 2.5, so
  an If after it can compare it, e.g. `value > 10`);
  `password`; `yes_no` (true or false); or `choice` (one of its **Options**, which only
  this kind has). Only a password answer is hidden (`***` in the Log, Inspect, Data preview
  and the run history); any other answer shows as it is. Runs nobody can answer (scheduled
  ones, `taskloom run`) use its **Default**, which every kind but password has; for kind
  number it must be a number (or have `{{name}}` placeholders, read as the block runs), or
  Validate and runs refuse the flow. A password never comes
  from a Default: its **Stored secret** setting names the card's row that holds it, as
  CARD.key (e.g. `UAT.password`, stored with `taskloom secret set UAT.password`; see
  Credentials), and runs nobody can answer use that one. With nothing there, such a run fails
  at the block and says what is missing; a run whose card, key or value is missing stops
  before its first block, naming each one missing.
- In Ask User's question box, the **Default** of a text or number question is shown in
  grey in the empty box, with a note under it: OK (or Enter) with the box left empty
  answers the Default, and the Log says so; what you type replaces it. A choice question
  opens on its Default; for yes_no, Enter presses the Default's button (Yes without one); a
  password box shows no Default. The box waits above the editor without blocking it, so
  **Stop** can be clicked while it is open. When the run stops waiting for the answer (you
  press Stop, the block's Timeout runs out, or the run ends), the box closes by itself and the
  Log says why; what was typed into it is not used, and a retry asks again in a new box.
- **Python and SQL code** (Python Code, Polars Transform, DuckDB SQL, Run Query and blocks
  of your own) is written in a code box: keywords, strings, comments and numbers in their
  own colours (only on the screen), each line's number on the left (as in error messages,
  e.g. `(line 3)`), and long lines unwrapped, with scroll bars, unless you tick **Wrap
  lines** under the box (for every code box; remembered in `editor.ini`). Enter starts the
  new line as deep as the one before (one level deeper after a Python line ending with `:`),
  Tab inserts spaces to the next multiple of 4, Tab and Shift+Tab indent and unindent the
  selected lines by 4 spaces, and Backspace after indentation goes back a level.
- **A new block where you write code** (added in the editor) starts with a few lines of
  comments, in its language's own form, that show with small examples how to use it: DuckDB
  SQL (`--`: each connected table by its name in Inputs, at first `input`; `:name`
  parameters; its `result`), Run Query (`--`: `:name` from the flow parameters or its
  `params` input; its `result`), Polars Transform (`#`: `df`, `pl`, `params["name"]`; its
  `table`) and HTML Template (`<!-- -->`: `{{name}}`, `{{name:format}}`; its `html`). No need to
  delete them: what you write below or between them runs as if they were not there (SQL is
  sent with its comments), and code that is only comments counts as empty, so Properties,
  Validate and runs say it is required (e.g. `load: SQL is required`); an HTML Template of
  only comments shows every input in turn, as an empty one does. A new If block's condition
  starts with `# No need to delete this. Examples: value > 10, value is True, value ==
  'Option A'`: lines starting with `#` in a condition are comments, and one of only comments
  is `Condition is required`. A Python Code block of only comments still runs (its output
  is `{}`), and Inspect's message starts empty. Blocks already in a flow file, and pasted ones, keep
  what they have.
- The large **+** just right of the last tab (as tall as the tabs) opens a new flow (as File → New flow).
- **File → Save as…** saves a copy of the flow, opens it in a tab of its own and shows it.
  The original's tab stays as it is, with its file, its unsaved changes (the copy has them
  too), its undo steps, its results and a run still going. The copy has no results (saved over
  the file of a flow that ran before, its Run history still lists those runs), and does
  not run by itself: **Active** is unticked in its Schedule blocks, a `triggers:` list written
  in the file (see Schedules) is left out, and the status bar says so. Tick Active and save to
  schedule the copy too. A new flow that has no file yet gets its first one, in the same tab.
  A file open in another tab is never saved over: choose another file, or close that tab
  first.
- Each open flow's tab shows a turning circle while the flow runs, whoever started it (you, the
  scheduler service, a terminal, another window), else its last result (a coloured dot; a red ✕
  while any line's last run failed, else a grey ✕ while one was stopped) and, when it is
  scheduled, a clock; hover
  the tab for how each start block's line last ended (e.g. `manual: ok 2026-10-20 10:28:20`;
  re-running a block counts for the lines it is in) and when it runs next. Bottom left, **2 running · 5 scheduled**
  counts the flows of this computer; hover it (or click it) for the list, and choose a flow to open it.
  First the flows running now, each with since when and an icon that says how it was started: a play
  sign for the editor, a clock for a schedule, `>_` for a terminal (a run started before 0.48.0 has none).
  Then, in grey, the scheduled flows with their next run, those waiting for their turn, and those that cannot
  run because their file is gone, cannot be read now (e.g. its drive is not connected or does not answer; the
  editor goes on meanwhile, and the flow shows as usual once the drive answers) or has a mistake. A flow
  scheduled on a server is not in the list. While the scheduler service is off, the tabs and this list say so
  instead of a next run.
- **Run now** (it first says what it will run; you can turn that off) saves, checks and
  runs the flow in a separate process: blocks show their
  status live, the **Log** shows the selected block's messages (see below; when a block finishes, its line
  gives the full path of each table it produced, to copy; what a database driver or library
  prints shows as plain `OUTPUT`; a long message, over 200 lines or over 20,000 characters,
  shows its first 200 lines and a **show all**, see Inspect below), **Data preview** shows
  everything the selected block produced (tables as a grid, other values as text, whole: a
  5 MB API response down to its closing `}`, to scroll, find in and copy; a line over 2,000
  characters is shown as lines of 2,000, Find still finds a word across such a break and
  Copy gives the line back as one; a table
  inside a dict or list also on its own, by where it is, e.g. `output.combined`; HTML as a
  page, see below; for a block
  that failed, its whole error, in a box that scrolls, to select and copy). It is empty with
  no block or several selected, and from the start of a new run until the selected block has
  a new output, or you select a block again. And
  **Run history** lists every run of the flow as its own row, newest first, whoever started
  it (Run now, the scheduler service, a terminal). With a block selected, it lists the runs
  that block took part in, with the block's own **Status**, **Duration**, **Tries**,
  **Inputs**, **Outputs** and **Error** (a skipped block has no duration and no tries);
  **Show all**, or a click on an empty spot of the canvas, lists the flow's runs again.
  **Inputs** and **Outputs** have a line for each hole, with what came in or went out of it:
  `rows: table, 1,204 rows × 8 columns`, or the first 60 characters of any other value. A
  connected input that got nothing says `nothing`; a dash means that nothing came in, or
  nothing went out (a block that failed before it read its inputs, or was skipped). A block
  in a Loop shows its last item to end, and says so (`(last of 12 items)`), and passwords
  show as `***`. A run from before Taskloom kept its inputs says `not kept`. **Click a run**
  to see what the block gave in it in Data preview, which then names that run (`From run #12
  · 2026-12-19 14:03:22`); the canvas stays as it is, and the other blocks you select show
  what they gave in that run too, until you press **Back to the latest** beside its name
  (**Back to the run on the canvas**, while the canvas shows an older one) or a new run
  starts. A run started while the flow is open
  comes in as it goes, also while an older run is shown or one of yours is going. The run you
  select (click its row) stays selected as runs come in and finish (with Ctrl+F open, the
  current match stays on its run and the count follows), and the list stays where
  you scrolled to (at the top, each new run shows at the top); a selected run that Keep runs
  removes leaves nothing selected. The runs
  are those of the flow's file, however its path is spelled (through a link, with `..`, or
  in other case where the file system ignores case). It reopens any past run; its
  **Started by** column says what started each
  run: its start blocks (e.g. `manual`, `nightly`), or `only BLOCK` / `from BLOCK` for a
  re-run. Right-click a run → **Copy executed query** copies the SQL a Run Query or DuckDB SQL
  block sent in it, also one the database refused, with each parameter's value written in
  (`'O''Brien'`, `DATE '2026-01-16'`, a secret as `<hidden: secret CARD.key>`), to paste into a
  SQL tool and run; several such blocks are listed in the order they ran, and a run in which
  no query ran (or one recorded before runs kept their queries) says so. **Stop** cancels.
- **HTML shows as a page** in Data preview, on white as in an email, and as its code when you
  press **Source** (at the right of its name; **Page** goes back). That is what HTML Template
  and Table Stylizer give, and any other text that begins (comments aside) with
  `<!doctype html>`, with an HTML tag that is also closed, e.g. `<p>3 orders are late</p>`, or
  with one that HTML never closes, e.g. `<br>`. Source stays pressed while you
  look at that same output, also as you run the flow again. A page over 200 KB opens as
  Source and says so with its size: Page still draws it, which can take several seconds in
  which Taskloom does not answer. So does a smaller page that is slow to draw, which can take
  minutes and says why: it has very many table cells, or many of them in tables inside tables, where each
  table around another doubles the time (100 rows of 4 cells in the innermost of 8 tables
  take about 3 seconds). Ordinary emails, which are laid out in tables too, open as pages.
  Showing a page never fetches anything from the internet, opens no file and runs no script,
  and a click on a link opens nothing: a grey box stands where a picture or a chart would be
  (the email has them). A page has the look that Send Email gives it; an email program or a
  browser can place things a little differently.
- **Ctrl+Z in a text field** (Cmd+Z on macOS) takes back what you typed in it, step by step:
  letters typed one after another are one step, and so are letters deleted that way; a new line
  or a letter somewhere else in the text begins another. A paste, and what a button, a list or a
  file you choose writes in the field, is a step of its own. **Ctrl+Y** or **Ctrl+Shift+Z** brings
  it back. Every field of every block, flow and window (Settings, Connections, …) keeps
  its own steps until you close Taskloom: also after you go to another field, block or tab, and
  after you close the flow or the window and open it again. A value changed elsewhere meanwhile
  (on the canvas, by an Undo there) is one more step. With nothing left to take back, nothing
  happens. On the canvas the same keys undo and redo changes of the flow, where all you typed in
  one visit to a field is one step. The one exception is a password: what you type in its field
  is forgotten once you leave it. The steps are kept in memory only, up to 1,000 for a field and
  32 MB for all of them (the oldest go first).
- **Ctrl+F** (Cmd+F on macOS) in the Log, Data preview, Run history or a code box opens a find
  bar at its bottom (just under a code box) that counts (`3/12`) and highlights the matches of
  what you type, or of the text selected there, and steps through them with Enter and
  Shift+Enter (or ↓ and ↑) until Esc, with a `.*` toggle for regular expressions (on as the
  editor starts; a pattern that is not valid shows in red and says so) and an `Aa` toggle to
  match case (off), both shared by every find bar while the editor runs.
- **After a run, hover** over any input, output or connection line to see the value that
  went through it (a table over 10 rows: its first 5 rows, `…`, its last 5). Every run's
  values are kept in **Run history** (double-click a run, then hover) for as long as its start
  block's **Keep runs** says (by default `keep_runs_for`: 5 years). The message under a block
  stays one line, and a result too long for it ends with how many characters it has, e.g.
  `✓ result: {'orders': [{'id': 1, … (4,830,112 characters)`. Hover over it to read it (of a
  long value its first 4,000 characters, then `… (4,830,112 characters)`; all of it is in
  Data preview);
  its bottom right says when that result was made, the time the block finished in its run (e.g.
  `results from 2026-10-31 14:03:22`; none while the block runs). The canvas follows the runs
  of the flow, including scheduled ones: each block shows its result from the latest run it
  took part in, and a run that starts clears only its own blocks. Opening an older run from Run history shows only that run (the blocks not
  in it show nothing) until you start a run or open the newest one. A flow you open starts
  with no run's marks on the canvas; its latest run is in the Log.
- **The Log** shows the lines of the block you select, and only that block's: what it
  printed, its warnings and errors, a problem that stopped a run before it began, why it was
  not run again (the editor then selects the block it is about). With no block selected
  (**Show all**, or a click on an empty spot of the canvas) it shows **All blocks**, and with
  them the lines about no block: each run's start and end, in bold, and what is about the
  whole flow. Every line starts with its date and time. It opens on the **Latest run**: the
  runs going now, or else the one that ended last. **Earlier runs too** (top right) puts the
  flow's earlier runs above it, as far back as Run history keeps them: 2,000 lines at a time
  while you go on working, and after 20,000 lines the next ones as you scroll up to the first
  (up to 50 million characters in all: runs that do not fit are in Run history, to open there,
  and the Log's first line then says which). A run you open from Run history is there on its
  own, until you press one of the two or start a run. Right-click → **Clear log** empties the
  Log of this flow until you open the flow again; lines written after it still come, and Run
  history keeps every run.
- **A run you did not start here** (the scheduler service did, or a terminal, or another window
  of Taskloom) comes into the Log of its open flow while it goes: each line at most 3 seconds
  after it was written, and the canvas shows which blocks have ended and which one runs now, as
  for a run you start with Run now. When you open a flow while such a run goes, its lines are
  there from the first on. If one of yours goes at the same time, the Log shows the lines of
  both; when both have ended, it shows the one that ended last (**Earlier runs too** adds the
  other). The tab you look at, such as Data preview, stays in front. Only the text that a
  library or a database driver prints by itself (a line marked `OUTPUT`) is not there: Taskloom
  keeps it nowhere, so you see it only while a run you started here goes on, or in the terminal
  that runs the flow. What your code prints with `print()` is kept, and is there.
- **A block's earlier results:** right-click it → **Results of this block…**: one row per
  run it took part in, newest first, with the run, when it started, what started it, how
  the block ended and its result or error. Select a row to see the values the block's
  outputs held in that run; **Show this run** (or double-click the row) puts that run on the
  canvas.
- **A new block is new, a renamed one is the same block:** a block you add or paste has no
  results, Log lines or runs, also when an earlier block of the flow had its name. A block you
  rename keeps its own. For this, a block you add, paste or rename has an `id` line in the flow
  file (a renamed one: the name it had, e.g. `id: load_sales`); a block without one goes by its
  name. **Save as…** takes the ids into the copy, and the runs stay with the file they ran
  from. If you copy a block's part of the file by hand, with its `id`, the first of the two
  keeps the results; the second is new, and gets an `id` of its own when you save the flow in
  the editor.
- **Text on the canvas:** drag **Text** (under **Annotations** in the blocks tree) onto the
  canvas, or right-click an empty spot (also inside a Loop) → **Add text here**, for titles
  and remarks. Double-click it to write in it. When it is selected, drag the square past its
  corner to make the text bigger or smaller, and the square on its right to change where it wraps.
  Properties has its style (title, heading, normal, small), bold, italic, underline and
  any font installed on your computer. Text does not run.
- **Arrows and Boxes on the canvas:** drag **Arrow** or **Box** (under **Annotations** too) onto
  the canvas, or double-click it there: an arrow to point at something, a Box to go around some
  blocks. Neither runs, takes a line or changes what the flow does. Drag an arrow by its line; when
  it is selected, drag one of its ends. A Box is behind the blocks and you grab it by its frame: a
  click inside it reaches what is there. Drag the frame to move the Box with everything that is
  wholly inside it (a block that sticks out stays), or, when it is selected, one of its corners
  to change its size. Properties has the heads of an arrow (one end, both ends or none), and the
  colour, the thickness and **Dashed** of both. In the flow file they are under `notes`, e.g.
  `note_1: {shape: box, x: 120, y: 200, width: 240, height: 160, color: '#ff8c00'}` (keep the
  quotes around a colour); a shape written wrongly there is drawn as it would come, and
  Properties says in red what to correct.
- **Retry after a fix:** right-click the block →
  - **Run only this block, with the same inputs**: only that block runs, with what reached
    it in the newest run among the results on the canvas of the block and the blocks before
    it, or in the newest re-run that carries on from that run (the menu names the run). So
    it gets what a block before it made when that block was run again on its own, and what
    a run that ended before reaching it (stopped, or its process died) made up to there.
    While the canvas shows a run you opened from Run history, or a run whose state you
    loaded (see Load a run's state below), that run is used as it is.
    The other blocks keep their results (`taskloom run FLOW --only BLOCK --inputs-from RUN`);
  - **Run from this block on, with the same inputs** (or **with inputs I choose…**): that
    block and every block after it
    (error handlers too) run; the blocks before it are not run again, what they held in
    that run is used (`--from BLOCK --inputs-from RUN`).
  Inputs that held a password are never saved, so such a block needs a full run. Blocks get
  what a full run would give them now. A result made before an earlier block ran again is
  marked old: **old ·** before it under its block, in grey with a grey border (a failed
  one keeps its ✕), and **(old)** in Data preview; hovering it says which block ran again,
  in which run, and what to do to make it new. A Loop that carried on, or a Merger set to each
  line as it finishes, is old too, with what follows it, while it keeps items made with what a
  block gave before it ran again (see Running again under Loops).
  Retry the old blocks in the flow's order, or choose **Run from this block
  on** on the first of them: retrying a block past an old one is refused, and Taskloom says
  which block to retry first. When nothing reached one of its inputs, the refusal names the
  block to run from instead, the nearest one before it that gives it all it needs: for a block an If
  skipped, the If; for one after a Loop, the Loop. The Loop's items that worked keep their results
  then, or, when these were made of something older (e.g. of a block you ran again since), it says to run
  all its items again. When no one block does, it names the blocks whose results are old or missing and
  says to run the whole flow.
- **Test a block with values you choose:** right-click it → **Run only this block, with
  inputs I choose…**. Each input is filled in with what reached it in the same run as
  above: the newest among the results of the block and the blocks before it, or the newest
  re-run that carries on from it (the window names that run; empty if neither the block nor
  a block connected into it shows a result, and then "with the same inputs" is greyed out);
  change any of them and press Run. Write values as Python: `42`, `'text'`,
  `[1, 2]`, `{'a': 1}`, `None`; tables as `table('data.csv')`, `table('data.parquet')` or
  `pl.DataFrame({'a': [1, 2]})`. An empty field means no value. Next time the window shows
  what you typed and works it out again, so after editing `data.csv` just press Run.
  An input with a typed value starts from that value, and "with the same inputs" gives it
  the value it has now. (`--input NAME=VALUE` with `--only` from a terminal.)
- **Load a run's state:** to carry on from where a run was, like a saved game, right-click
  it in Run history → **Load run state**. Every block shows its result from that run; for a
  re-run, the blocks it did not run show theirs from the run it carried on from. A bar above
  the canvas names the run and when it started (e.g. `run #12 · 2026-11-20 10:28:20`), with
  a **Leave** button. **Run only this block** and **Run from this block on** then take their
  inputs from that run. Each such re-run is a new run and becomes the loaded state (the bar
  names it); blocks after it that it did not reach keep their result, marked old. Runs that
  finish meanwhile (on schedule, from a terminal, in another tab) do not change what the tab
  shows; they still come into Run history. A full run (**Run now**) or **Leave** ends the
  loaded state: the tab shows the newest results again. Loading never changes the run it
  loads. Double-clicking a run still only shows that run, as above.
  - A value that was not kept is named when you hover its block, with why: it held a
    password, which is never written to disk, or it cannot be saved (e.g. an open
    connection). A re-run that needs it is refused before anything runs, saying why.
  - A run still going, or one whose files are gone (cleaned up by Keep runs, or deleted),
    cannot be loaded: the menu item is greyed out and says why. If the loaded run's files
    are cleaned up while it is loaded, the bar says so, and a re-run from it is refused:
    leave it and run the whole flow.
  - If the flow has changed since that run, Taskloom asks first. **Show on today's flow**:
    blocks deleted since are left out, and blocks added since show nothing. **Bring back the
    flow as it was**: that version, from the flow's Git history (see Versions with Git), goes
    into the tab as unsaved edits, which Edit → Undo takes back; it is greyed out when that
    version is not in the history. Or **Cancel**. The bar says which you chose. A re-run
    saves the flow before it runs: while the flow brought back is in the tab, Taskloom first
    asks **Save the flow as it was?**, since it replaces the flow its file holds now.
  - A tab with a state loaded when Taskloom closes opens with it loaded the next time (on
    today's flow if the flow has changed since; nothing is asked). If that run was cleaned
    up meanwhile, the bar says so and the tab shows the newest results.
- **When a block fails**, the Log says which block, what came into each input (from which
  block and with what value, or the value typed into it) and, for Python Code, the code around the failing line and
  the values of your variables (each input and variable on one line; one too long for it
  ends with how many characters it has, e.g. `… (33,412 characters)`). A failure Ask User expects (you chose **Don't answer**;
  nobody can be asked, e.g. in a scheduled run, and it has no Default, or for a password no
  stored secret (one never saved stops the run before its first block); an answer that is not
  one of its Options; kind choice
  without Options) says so in a short message,
  without a Python traceback. It is a failure like any other: it goes out the block's
  `error` output, and a retry setting on the block asks again. When you run a block again
  (Retry after a fix, Test a block with values you choose), each connection into an input
  shows what came by it in the earlier run (or what you typed), and "(nothing arrived)" only
  when nothing came by it, e.g. the path an If did not take or an input you left empty.
- To check data mid-flow, put an **Inspect** block (Debug) between two blocks: it passes
  the data on and shows it in the Log and Data preview. A table's columns line up as in
  its hover tooltip: in the Log it is a small look at the table (its count of rows and
  columns, its first 5 and last 5 rows, cells shortened with `…` at 60 characters); the table
  with its cells whole is in Data preview's grid. A long message (over 200 lines or over
  20,000 characters) shows its first 200 lines in the Log, then how much more there is and
  a **show all**, e.g. for a 5 MB API response
  `… 236,565 more lines (4,830,112 characters in all) · show all`. Press **show all** and
  Data preview comes to the front with the whole of it, under
  `Log message of inspect_orders, 09:02:41: 236,765 lines`, until you select a block. In a
  terminal the message is printed whole. In its **message**, `{{ }}` holds a Python expression,
  e.g. `Healthy: {{value['healthy']}}`; single braces are plain text. Example:
  `examples/check-app-health.yaml` (Health Check's `result` output says healthy or not).
  - A value that is a picture's path (.png, .jpg, .jpeg, .gif, .bmp, .svg or .webp, e.g. a
    Chart's `image`; a relative path is in the flow's folder) shows in the Log as its full
    path with the picture under it, scaled down to fit 640 × 640 (in a terminal, just the
    path). If the file has gone since, the Log says so.
  - Tick **Show as Markdown** to draw the message (or, with no message, a text value) as
    Markdown: `#` headings, `**bold**`, `*italic*`, lists, `| tables |`, `` `code` `` and
    code blocks. Lines next to each other join into one paragraph, so leave a blank line
    between paragraphs. Mermaid diagrams (```` ```mermaid ```` code blocks) are drawn as
    pictures, offline, on the Log's background (drawn again at once when the editor turns
    light or dark) and scaled down to fit 640 × 640 (in a terminal, the Markdown as
    written); one that cannot be drawn shows as written, with a note saying why. Links are
    shown but open nothing.
  - Past and scheduled runs reopened from Run history show the same pictures and Markdown,
    and the same first 200 lines of a long message, whose **show all** still opens all of it.
- **Several blocks connected into one input of a Python Code block:** that input is a dict
  keyed by each block's name (as on the canvas), with its output as the value, in the order
  of the connections, e.g. `input["load"]`; with one block connected it is that block's
  output. A block that connects two of its outputs there is keyed `block.output` (e.g.
  `check.result`, `check.details`). Only the blocks that delivered are in it (after an If, the
  path that ran). Other blocks that take several connections into one input (e.g. Inspect)
  get a list, in the order of the connections; HTML Template's `data` names each one (see
  Reports and email).
- **One error handler for many blocks:** connect the red `error` output of every block you
  want covered to one input of one block (e.g. a Python Code block); it runs once and gets
  the errors of the blocks that failed, each naming its `block` (a Python Code block gets
  them as a dict keyed by those blocks' names). Example: `examples/shared-error-handler.yaml`.
  A failure is handled only when a block its error goes to runs: if every one of them is
  skipped (e.g. it also needs the failed block's data, or has one input per covered block and
  not all of them failed), the run fails, as if the error output were not connected.
- **Python packages:** Tools → Python environment creates your own Python environment and
  installs packages with pip. Tick **Run in my Python environment** on a Python Code
  block to use them (`taskloom env create`, `taskloom env pip install NAME` from a terminal).
  A Python Code block you add in the editor starts with it ticked (the flow file says
  `use_environment: true`; a block whose file leaves it out runs in Taskloom's own Python,
  where your code also has `pl`, `Table` and `ctx`) and with a few lines of comments as its
  code that show what your code receives and sets: each input as a variable named as in
  Inputs, several connected blocks as a dict keyed by their names, tables as pandas
  DataFrames, `params`, `print()` to the Log, and what goes out. As it is, that code runs
  and its output is `{}`.
  In your environment every table a block receives, also inside a dict or list, is a pandas
  DataFrame, so a block with a table among its inputs needs pandas and pyarrow there
  (`taskloom env pip install pandas pyarrow`); without them it fails before your code runs
  and says so.
- **What a Python Code block passes on:** unless your code sets `output`, its `output` is a
  dict of every variable your code creates, by name, e.g. `{"sales": ..., "region": ...,
  "north": ...}` (`{}` when it creates none). Not in it: its inputs (e.g. `input`), `params`
  and the helpers (`print`, `log`; in Taskloom's own Python also `pl`, `Table`, `ctx`), the
  modules it imports, the functions and classes it defines, and names starting with `_`
  (e.g. `_scratch`). To send something else, set it yourself, e.g. `output = north` (or
  `output = None`): that is what goes out. Other Outputs you name are produced only when
  your code sets them. A DataFrame (pandas or polars, or a pyarrow Table) comes out as a
  table, also inside a dict or list at any depth, and the run keeps it with the rest, so
  **Run only this block** or **Run from this block on** (with the same inputs) on a later
  block gets the dict again, tables included. Hovering the block's result shows each
  table's size, and Data preview shows each table on its own (e.g. `output.combined`).
  A variable that cannot be passed on (an open file, a generator, a database connection;
  in your environment also a value Taskloom's own Python cannot read, such as a pandas
  Series) is left out, and one line in the Log names each one and why. In your
  environment, an output you set to such a value fails the block, saying why.
- **`print()` in a Python Code block** goes to that block's Log (and run history), like
  `log("...")`, each line as it is printed, also in your environment: a run that you stop,
  or that is killed, keeps every line it had printed (only a power cut may lose the last
  ones). `sys.exit()` ends the code there and the block succeeds; given a value other
  than 0 (e.g. `sys.exit("no data")`) the block fails.
  The screen shows the environment in use; **Use an existing environment…** picks one you
  already have (the `python_env` setting).
- **A Python Code block as a block of your own:** right-click it →
  **Create reusable block…**, choose **Global** or **Local**, give it a name (its title),
  say what it does and what its inputs expect, and press OK. A name another block already
  has (as its title or block type, Global or Local) is refused. A Global block made later,
  from another flow, with the name of a flow's Local block: Validate names both in that flow
  (`have the same name: rename one of them`), and it does not run until one is renamed.
  **Global** (chosen as the window opens) saves it as a Python file in your blocks folder (e.g.
  *Tidy names* → `blocks/tidy_names.py`, block type `user.tidy_names`) and lists it at once
  under **User Created**, its hover text saying what it does and what its inputs expect.
  Added to any flow, it runs that block's code on what is connected to its inputs, with the
  same inputs, outputs and **Run in my Python environment** choice, in the editor, with
  `taskloom run` and on schedule. It has no Code field (its Properties say what it does and
  what its inputs expect): to change its code, edit its file or make a new one. The block it
  was made from stays as it is.
  **Local** keeps it in this flow only: its definition is kept in the flow file (see
  *Flows*), not in the blocks tree, and the block itself becomes its first copy, its name,
  place, lines and typed values kept. **Copy** and **Paste** make more copies, also in
  another flow's tab: the definition comes with them, even after the last copy was deleted.
  Pasted into a flow whose Local block of that name has other code, or where a Global block
  has its name, it is kept under a new name (`shout_2`) and the status bar says so; with the
  same code, the copy joins that flow's. Properties of any copy show its Inputs, Outputs and
  Code under "Shared by N blocks: an edit changes all N": an edit there changes every copy
  (each keeps its own typed values), and renaming an input moves every copy's lines and
  typed values. An input that a copy still has a line or a typed value on cannot be removed:
  the message names each such copy and what it has there. Deleting the last copy removes the
  definition, and one Undo brings back both. Right-click a copy →
  **Promote to global reusable block…** makes it Global: it asks first (Undo cannot remove
  the global block's file), saves it in your blocks folder named with its title (another name
  you give, if that is taken), and every copy in the flow then uses it; the flow file no
  longer holds the definition. To delete a block of your own, right-click it under **User Created**
  in the blocks tree (or select it and press Delete) → **Delete block…**: once you say yes
  to a question naming its file, any other blocks that file defines (deleted with it) and
  the blocks of open flows that use it (shown as unknown blocks from then on), the file is
  deleted and the block is gone from the editor at once (the User Created group too when
  none is left); built-in blocks cannot be deleted.
- **Your work is safe:** unsaved changes are copied to a recovery folder as you work, and
  the flows you had open come back with them after a crash or a restart. If the editor
  ever closes unexpectedly, the details are in `crash.log` in your Taskloom folder. An
  error the editor does not catch is shown in a box, written to `crash.log` and, when you
  started the editor from a terminal, printed in that terminal too. The
  list of open flows is kept in `editor.ini`, so a new version opens where you left off.
- Connections: use **New…** or **Edit…** next to a block's connection field (the field is named
  by the type it needs, e.g. **API Connection**, and lists the connections of that type), or
  **Tools → Connections**, where **New…** asks for the type first. Type the password in the
  Password field (it is stored in the system's secure store as a row of a card named after
  the connection, e.g. `warehouse.password`, never in a file), or choose a row of your cards
  in the list beside it (e.g. `DEFAULT.password`, also the keys a card takes from another): the
  connection then names `secret:DEFAULT.password` and stores nothing.
  Click **Save and test connection**. A database
  connection asks for its driver .jar file(s) first, then the Driver class, URL, User name
  and Password. Choosing the jar(s) with **…**, or typing or pasting their paths (separate
  several with `;`) and then leaving the field or pressing Enter (there it does not save),
  fills in the Driver class from the jar (JDBC 4 drivers name it in
  `META-INF/services/java.sql.Driver`): when the jar names several, you choose one; when it
  names none (an older driver), a note under the Driver class says so and you type it. A
  class you typed is replaced only if you say so. A typed path that does not exist is named
  under the jar field. **Login time limit (seconds)** is how long a database connection gets
  to log in (empty: 30 seconds), for every block that uses that connection and for **Save and
  test connection**; past it, the error says so: `could not log in to warehouse within 30 s`.
  A limit that is not a whole number of seconds, 1 or more, is refused, and nothing is saved.
- Java gets the jars of every database connection at once (one class path), so a
  connection whose own jars do not hold its driver class can still connect through another
  connection's jars. Tools → Connections warns about it on that connection, naming the
  connection it relies on (removing that one breaks it), and **Save and test connection**
  says the same when it connects. Give each connection its own driver jar.

## Versions with Git: Save & Commit

**File → Save & Commit…** keeps versions of a flow in Git. Its window says where the flow is
committed, and asks for a message and the name and email to commit with; its **Save &
Commit** button saves the flow, then commits that file, and only it, to the Git repository
of the flow's folder (found in that folder or a folder above it, as Git finds it). With none,
it creates one in the flow's folder, so normal Git tools see it. Nothing else is staged or
committed: files you staged stay staged, and data, outputs, other flows and your Taskloom
folder stay as they are. A flow that is the same as in its last commit makes no commit.

- Saved does not mean committed: File → Save (and the saves of Run, Validate and closing)
  never commit. The next Save & Commit commits whatever differs from the last commit.
- It refuses, before saving anything, when the repository has no branch checked out
  (detached HEAD), is in the middle of a merge, cherry-pick, revert or rebase, cannot be
  read (e.g. a split index), or ignores the flow (not committed yet), and when it would have
  to create a repository in your home folder or at a drive root. File → Save still saves.
  When the commit fails after the save (e.g. another program is using the repository), it
  says so: the flow is saved; Save & Commit again once that is fixed.
- The name and email are the ones you typed last (kept in `editor.ini`), else `user.name`
  and `user.email` of your Git config.
- **Amend the last commit** (a box in that window) puts a new commit in the place of the last
  one: to correct its message, or to add what you forgot. Ticked, Message has that commit's
  message to edit; unticked, what you had typed is back. The window names the commit and says
  what changes in it: its message and this flow (added, if that commit does not hold it). The
  other files in it, the commits before it, its author and author date stay (you are the
  committer), and files you staged stay staged. A signed commit loses its signature. The box
  is grey when there is no commit yet, and when the last commit is already pushed: others may
  have it, so it must not change. Pushed means that it is in a remote branch that this
  computer knows of (`git branch -r`); Taskloom asks no server. Nothing is committed, and the
  message says why, when the last commit is another one by the time you press the button, or
  was pushed meanwhile, or would have no change left (the flow is again as it was before it).
- **Save as…** gives the copy the original's history up to its last commit. In the same
  repository, one commit *Copy a.yaml to b.yaml (Save as)*: `git log --follow -- b.yaml`
  lists it, then a.yaml's versions (and never a.yaml's later commits). In another folder's
  repository (created there if there is none) each version is committed again, oldest
  first, with its message, author and date (you are the committer). Saving as over a
  committed file first commits its removal. Changes not committed yet are in the copy's
  file, not in its history (it shows as modified). A flow never committed, or in no
  repository, gets nothing in Git. When the history cannot be copied (e.g. no name and email
  known yet: give them once in Save & Commit), the copy is saved and Taskloom says why; put
  that right, close the copy's tab, and Save as… over its file again.

**File → Commit History…** (just under Save & Commit, for a saved flow) opens a window of
its own with the commits of the flow file, newest first: each card shows the message and, at
its bottom right, the author date and time and the short commit id (so the versions Save as
copies keep their dates). Typing in its search field (`.*` regular expressions, on as it
opens; `Aa` match case, off) filters the cards at once, grouped by where they match: first
the commit message, then the outputs of the latest run of that version, then the code of its
blocks (Python, SQL, Polars, HTML templates, If conditions, every code setting), then
anything else in the flow file; each card says where. Up and Down move through the cards,
also from the search field. On the right, a read-only preview draws the flow as it was at the
selected commit, with the results of the latest run made with exactly that version under its
blocks (hover one for its outputs, as on the canvas). Each run keeps the Git blob id of the
flow file's bytes it ran, so a run of changes not committed, or one from before runs kept it,
is no version's run. **Restore this version** puts that version into the flow's tab as one
change (Undo takes it back); nothing is written until you save it, and Save & Commit then
commits it as the newest version, the older ones kept. A Save & Commit adds its commit to the
open window (with Amend, in place of the last one); closing the flow's tab closes it.

**Compare two versions:** in Commit History, right-click a commit → **Show source diff against
previous version** (the commit before it in the flow's history; greyed out on the oldest one,
which after Save as is the oldest of the history it carried over) or **Show source diff against
current version** (what the flow's tab holds now, changes not saved included). A window opens
on top with the flow file's text side by side, the older version on the left. Its title names
both versions: each commit's message and time, or `current`, or `current (not saved)` while the
tab holds changes not saved. Added lines are marked green, removed lines red and changed lines
blue, and the changed characters inside a changed line too, in the light and the dark theme.
Unchanged lines stay level (filler lines on the other side, which have no number), both sides
scroll together, and each side numbers its own lines. **Next change** (F7) and **Previous
change** (Shift+F7) jump between the changes; when the two versions are the same, it says **No
differences**. Nothing can be typed in it. Ctrl+F finds in the side you clicked in, and Ctrl +,
Ctrl - and Ctrl 0 zoom both sides together, so the lines stay level. When the versions differ in
their line ends (Windows CRLF or Unix LF) or in the newline at the end, which the lines cannot
show, a line above the sides says so. Looking changes nothing: no file, no commit, no Git
setting.

Taskloom carries its own Git (dulwich): no Git program is needed. Its commits run no hooks
and are never signed, no `.gitattributes`, filter, LFS or line-end conversion is applied (the
committed bytes are the file's), and it never writes any Git config. Flow files are written
with LF line ends on every OS.

## Flows

A flow is a YAML file of blocks and the edges between them:

```yaml
params:
  day: {type: date, expr: "today() - bdays(1)"}       # previous business day
  day_key: {type: int, expr: "int(format(day, '%Y%m%d'))"}
blocks:
  q:
    type: db.run_query
    config: {connection: warehouse, sql: "select * from sales where day_key = :day_key"}
    retry: {policy: exponential, initial: 30s, factor: 2, max_delay: 10m, max_attempts: 5}
  save:
    type: data.write_file
    config: {path: "out/sales_{{day:%Y-%m-%d}}.csv"}
edges:
  - q.result -> save.table
```

- Each parameter has a type (text, int, float, bool, date, datetime or list) and either a
  `value` or an `expr`. One written otherwise (`day: 5`, a list under `params:`) is an error in
  Validate and on the Parameters tab: it names the line of the file and shows how to write it, with
  your own names. The editor never changes or drops what the file holds there; correct it in the file,
  then close the flow and open it again. `params:` with nothing after it is no parameters.
- `:name` in SQL binds a parameter with its type (a `list` as its items, for
  `where region in (:regions)`); `{{name:format}}` fills text.
- `{{name}}` placeholders work in every setting you type a value into, in every block: text,
  paths, whole numbers, numbers and each item of a list. `{{name}}` is the flow parameter
  `name`, or the value arriving at the block's own input `name` (not its run after);
  `{{name:format}}` formats it (`{{value:.1f}}`, `{{day:%Y-%m-%d}}`); single braces are plain
  text, and `{{{{` gives a literal `{{`. A number setting reads the filled-in text as its
  number (spaces around it ignored), within its own limits, e.g. `count: "{{value}}0"`.
  SQL code takes flow
  parameters only; other code (Python, Polars, If, Check File's Since and Check Table's Latest
  at least, and an HTML Template, which fills in its own `{{name}}`), yes/no and choice
  settings, a Splitter's At most at once (Validate checks the lines with it before the
  run) and a Table Stylizer's Only the first N rows take none. Validate
  (F7, `taskloom check`, `taskloom validate`) refuses a name that is neither a parameter
  nor an input of the block, and one that is both (`{{value}} could be the parameter value or
  the input value: rename one`). Nothing is filled in silently: the
  block fails before it does anything, naming the setting, the placeholder and why, when
  nothing is connected to that input or nothing arrived there, a table arrived (only a
  single value can be written into a setting: text, a number, a date or time, yes/no), or a
  number setting's text is not a number (`Seconds: {{value}} gave 'abc', which is not a
  number`).
- **Wait** (`logic.wait`) pauses for its **Seconds**, then passes its `value` input on:
  a number, `{{value}}` for the number arriving at its value input, or `{{name}}` for a flow
  parameter, e.g. `seconds: "{{pause}}"`. The Log says once how long it waits and until when
  (`waiting 90 s, until 14:05:30`). In the editor, the line at the bottom of the block says how
  long it waits (`⏱ waits 90 s`) and, while it waits, counts down the time left
  (`⏱ 00:01:29 left`), as a Schedule block's line counts down to its next run.
- Every block has an `error` output; connect it to handle failures.
- **Retry** (`retry:` above) tries a failed block again in place, after the delay its policy
  says, up to its `max_attempts`. An error that can never work is not tried again, and the Log
  says why (`attempt 1/5 failed: …; not tried again: a wrong password or a locked account`): a
  query the database refuses as wrong, a wrong password or a locked account, an HTTP answer
  from 400 to 499 other than 408 and 429, a missing setting. A block that may change
  something outside tells how far a failed try got, in its `error` output's `outcome`:
  `nothing done` (it failed before anything went out, e.g. it could not connect, or the
  server refused it), `part done` (the files it did, also in the Log: `part done: 1.csv and
  2.csv moved`) or `may have happened` (with what and when, e.g. `the email "Sales" to
  ana@example.com may already have been sent`). A try that did nothing is tried again, one
  that did part of its work is tried again for the rest only, one that may have happened is
  not (`not tried again: it may already have happened`). Such a block, its `error` output
  going to no block, ends **needs you**: check whether it happened before you run it again.
  The Log says what and when, once (`needs you: the email "Sales" to ana@example.com may
  already have been sent at 09:02:13`), Run history shows the block as needs you, and the run
  fails. On the canvas the block shows needs you in purple, with what and when (`needs you:
  the email "Sales" to ana@example.com may already have been sent at 09:02`; rest the mouse on
  it for the whole text); a Loop with an item that needs you shows so too, and under the block
  inside it that item is counted with `!` (`! 1 ✓ 2`). Opened from Run history, or with Load
  run state, the run shows the same, also for a block that was sending when Taskloom crashed.
  With its `error` output connected, the block ends failed and the Log says `may have
  happened: … at 09:02:13`. When doing its work twice does no harm, tick **Safe to repeat** in
  its Retry and timeout box (`safe_to_repeat: true` in the flow file; unticked, the key is
  left out): a try that may have happened is then
  tried again like one that did nothing, and the Log says `may have happened: … at 09:02:13;
  it is marked safe to repeat, so it may be tried again` (an error that can never work is
  still not tried again). Those blocks are Send Email, SSH Command, Start and Stop Remote
  Process, Move, Copy and Delete Files, an API Request that sends POST, PUT, PATCH or DELETE,
  and a Run Query whose SQL does not start with `select`, `with`, `values`, `show`,
  `describe` or `explain` (or a `with` that inserts, updates, deletes or merges). Properties
  shows the Safe to repeat box on these blocks only (on an API Request, as soon as you choose
  one of those methods), but not on the Files blocks: they keep track of each file, so their
  tries never may have happened.
- **Running again by hand** after such a try (`taskloom run flow.yaml --only send
  --inputs-from 12`, `--from`, carrying a Loop on, `--all-items`): when the new run would do
  again what may already have happened in run 12, it is refused before anything runs, naming
  each one: `run #12 has what may already have happened, and this run would do it again:`,
  then `  item 3, send: the email "Sales" to ana@example.com may already have been sent at
  09:02` (outside a Loop `  send: …`, on a Splitter's line `  line north, send: …`), then
  `check whether it happened first, then add --repeat to do it again, or --no-repeat to leave
  it and run the rest`. With `--repeat` it is done again. With `--no-repeat` it is not: the
  block (or the Loop's item) shows needs you, the Log says `needs you: the email "Sales" to
  ana@example.com may already have been sent at 09:02:13 (not run again)`, the blocks after
  it do not run, and the rest of the run does (the Loop's other items too, even with
  *stop*). In the editor (Run only this block, Run from this block on, and on a Loop Carry on
  or Run all again) one question asks first, before anything runs, naming each one with what
  and when, e.g. `Item 3 (send): the email "Sales" to ana@example.com may already have been
  sent at 09:02 (run #12).`, then `Send it again?` (`Run it again?` for a block that does not
  send). **Yes** does it again (`--repeat`), **No** leaves it as needs you and runs the rest
  (`--no-repeat`), **Cancel** (the default) runs nothing. A block marked `safe_to_repeat:
  true` is never asked about, and carrying a Loop on
  never runs again a block that worked or whose `error` output took care of it. A block that
  did part of its work does only the rest when you run from it or carry its Loop on (after
  `part done: 1.csv and 2.csv copied`, it copies 3.csv on), also after Taskloom crashed
  while it was at work; run from a block before it, it does all its work again, as what it
  gets may have changed (with Overwrite off it replaces the files it put there itself, never
  one that was there before). Any other of these blocks that was still at work when Taskloom
  crashed or the PC lost power counts as may have happened from the start of that try (`send
  may already have done its work`, or the block's own words once it began to send), until what
  it gave is kept. When the disk is full as a run keeps what a block gave, the run fails and
  names the file (`... outputs.pickle could not be saved: No space left on device`): make room,
  then run from that block or its Loop, which goes on from what was kept before. A
  scheduled run and a whole run of the flow never ask.
- **Run Query's Timeout** is the time limit for the query itself (none unless set). Stop or
  the Timeout cancels the query at the database, and a cancelled query writes no result. Past
  its Timeout the block fails: `the query ran past its Timeout of 5 minutes and was
  cancelled`; Stop says `the query was cancelled: Stop was pressed` in the Log. If the
  database does not let go of the query within 10 seconds, its connection is closed; a block
  whose query still has not ended then is not tried again (`its query may still be running at
  the database`), so a new try never starts while the old query may still be running. Logging
  in has its own limit, the connection's Login time limit (30 seconds unless changed; see
  Connections under The editor).
- Results stream to Parquet on disk, so millions of rows never sit in memory.
- **Typed values** (double-click an input with no line, see *The editor*): a block's
  `inputs:` holds a value of its own for an input, with its type (those of flow parameters):

  ```yaml
  blocks:
    filter:
      type: logic.python
      config:
        inputs: [rows, threshold]
        outputs: [output]
        code: "output = rows.filter(pl.col('amount') > threshold)"
      inputs: {threshold: {type: int, value: 10}}
  ```

  At every run (a whole run, inside a Loop and on a Splitter's line, a block run alone or
  from a block on, `taskloom run` and on schedule) the block gets it as if a line brought it,
  converted to its type as a parameter's value is (a list from a YAML list or from text,
  `a, b`). `{{name}}` in a text or in an item of a list is filled once, from a flow parameter
  or an input that comes by a line; naming another typed value is an error. Validate counts
  it as a supplied input, and names the block and the input of a value that also has a line,
  one that does not fit its type, one on an input the block does not have, or one on an
  input that takes no typed value (saying why, as its menu in the editor does); a run
  refuses to start with the same words. `--input NAME=VALUE` (with `--only` or `--from`) gives the
  input another value for that run.
- **Local blocks** (right-click a Python Code block → Create reusable block…, Local): the flow
  file keeps each one's definition under `local_blocks:` (its title, what it does, what its
  inputs expect, and the Python Code settings it runs with), and each copy is a block of type
  `local.<name>` with no `config` of its own, here with a typed value:

  ```yaml
  local_blocks:
    shout:
      title: Shout
      description: Says a word louder.
      inputs_help: "word: a word, as text. tail: what to add after it."
      inputs: [word, tail]
      outputs: [loud]
      use_environment: false
      code: "loud = word.upper() + (tail or '!')"
  blocks:
    greet_ana:
      type: local.shout
      inputs: {tail: {type: text, value: "?!"}}
  ```

  Every copy runs the definition's code, the same in the editor, with `taskloom run` and on
  schedule, with no file besides the flow. Validate names a problem in a definition once,
  with its copies, and a copy whose definition is missing from the flow file.

Built-in blocks: `logic.python`, `logic.if`, `logic.wait`, `logic.ask_user`,
`logic.loop`, `logic.splitter`, `logic.merger`, `data.duckdb_sql`, `data.polars`, `data.read_file`,
`data.write_file`, `data.statistics`, `data.detect_anomalies`, `checks.check_file`, `checks.check_table`,
`db.run_query`, `files.copy`, `files.move`, `files.delete`,
`servers.ssh_command`, `servers.start_process`, `servers.stop_process`,
`servers.health_check`, `servers.remote_extract`, `servers.api_request`, `servers.api_session`,
`reports.html_template`, `reports.table_stylizer`, `reports.chart`, `reports.excel`,
`email.send`.

### Splitter and Merger: lines that run at the same time

A **Splitter** (`logic.splitter`) starts lines: each connection leaving its `lines` output
starts one, which gets its own copy of the value that arrived at its `value` input. A line
is the block that connection goes to and the blocks after it, up to the **Merger**
(`logic.merger`) that joins the lines; the Merger and what follows it come after the lines,
also a block that uses a line's output too. A block a Splitter's connection goes to starts
its own line. A Splitter inside another Splitter's line is not supported yet: Validate
refuses it.

- **Lines run**: *at the same time* (as the block is added) runs the lines together, each
  line's own blocks one after another, in the flow's order. **At most at once** (a whole
  number, 1 or more; empty: all of them) limits how many run at once, to spare the database
  and the computer: the next line starts as soon as one ends, in line order. *One after
  another* runs line 1 to its end, then line 2, and so on. Line order is top to bottom by
  where each line's first block is on the canvas, then left to right; in this mode the canvas
  numbers the connections leaving the Splitter 1, 2, 3, and the numbers follow when you move
  the blocks.
- The Log says once how the lines run, e.g. `3 lines at the same time, at most 2 at once:
  load_sales, load_costs, load_stock` or `3 lines one after another: 1 load_sales,
  2 load_costs, 3 load_stock`; when no line runs (**Run only this block** on the Splitter), it
  says so: `no line runs: only split runs`. With nothing at its `value` input (connected by
  run after only), its lines get `None` and it says under it `its lines start with nothing:
  no value arrived`. While lines run at the same time the canvas shows each of
  their running blocks as running, each Log line keeps its block's tag, and the run history
  keeps every line, result and status as with one block at a time.
- **Lines connecting across**: a block of one line may use what a block of another line
  makes; it waits until that has arrived. A block that several lines lead to runs in the
  last of them, so one after another it runs once those lines have. The lines of two
  Splitters side by side may feed each other one way, into the first block of a line. In a run
  with two or more lines, each block gets its own copy of what it
  receives, so no line can change another's data.
- The blocks outside the lines run one at a time, in the flow's order, as in a flow without
  a Splitter; a Splitter left at one line runs it so too when its If one fails is *stop* (with
  the other two choices that line runs as a line, so its If one fails holds). While one of
  them waits for the
  lines (the Merger), a block after it that need not wait runs meanwhile: a line may be
  waiting for it.
- The **Merger** passes on its lines as its **Passes on** says. *All lines together* (as the
  block is added, and in a flow file that does not say) waits until every line connected to
  its `lines` input has delivered, then passes on one value, `{line name: that line's
  output}`, named as Python Code names inputs from several blocks: the block's name, or
  `block.output` when a block connects several of its outputs (also with only one line
  connected). *Each line as it finishes* is below.
- **A failed line**: the Splitter's **If one fails** says what happens (see *If one fails*
  below). *Stop* (as the block is added): no new line starts, the lines already running run to
  their end (nothing is cancelled), and the lines that never started are skipped (`not run:
  another line failed`). The Merger then fails, saying which (`load_costs failed: …`, in the Log
  too), and what follows it does not run; its error output handles that as any block's. *Go on
  with the others* runs every line; *try it again after the others* then tries the failed ones
  again, each from the block that failed. A line that still failed makes the Merger fail all
  the same, but it passes on `{line name: output}` of the lines that worked, so what follows
  runs with them, and its error output lists the failed lines. A line that delivered
  nothing without failing (an If sent it nowhere) makes the Merger skipped, saying which. The
  lines that succeeded keep their outputs: once you have fixed the failed block, right-click
  it > **Run from this block on, with the same inputs** (`taskloom run flow.yaml --from
  load_costs --inputs-from 12`) runs it, the rest of its line, the Merger and what follows;
  the other lines do not run again, their kept outputs reach the Merger. **Run only this
  block** on the Merger gets the lines' kept outputs.
- Stop cancels every running line at once, and the lines it ended show as stopped, not
  failed; a block's Timeout ends only that block.
- **Validate** (F7, `taskloom validate`, `taskloom check`) refuses, before any run, a layout
  that could never finish, naming the connection: one after another (or at the same time
  with an At most at once lower than the number of lines), a connection from a later line
  into the block an earlier one starts with, which would wait forever for a line that cannot
  start before it ends (`edge load_stock.output -> load_sales.stock: from line 3 of split into
  line 1, …`). In any mode it refuses a Splitter inside another Splitter's line, a block that
  takes from the lines of two Splitters side by side, and the lines of Splitters side by side
  that feed each other both ways. It warns
  about a Splitter with fewer than two lines and a Merger with fewer than two connections
  (except one that closes the runs of a Merger set to *each line as it finishes*: with one
  connection it joins every one of those runs). It warns, too, about a Merger given a
  `retry` or a `timeout` in its flow file: a Merger does no work of its own, so they could
  never help, and the run does not use them (Properties offers no Retry and timeout box for
  it, in either mode).
- **A run that cannot go on** never waits forever, whatever its layout: once no block is
  running and every block still to run waits for something no block can bring any more (a
  line's turn that never comes, what a block that cannot start makes), the run ends within
  about a second. The Log says which blocks wait for what (`the run cannot go on: load_sales
  waits for load_stock (line 3 of split), load_costs waits for its turn (line 2 of split,
  which runs its lines one after another), …`), each of them fails saying so, the blocks
  after them end as after any failure, and the run fails (`taskloom run` exits 1); inside a
  Loop, its item fails, and so the Loop. A run that is only slow is never ended so: a block
  running however long (also a Wait block, Ask User waiting for an answer, a block waiting to
  try again), and the lines waiting for it.
- **Each line as it finishes**: the Merger does not wait for every line; it passes on the
  lines' outputs one at a time, as each finishes (the value itself, not a dict), and the
  blocks after it run once for that line, as a Loop runs the blocks inside it once per item:
  up to the end of the flow, or up to a Merger set to *all lines together* further on, which
  waits for every one of those runs and passes on `{line name: what that run gave it}`.
  **At the same time** (shown for this mode: a whole number, 1 or more; 1 as the block is
  added) sets how many of those runs go at once; the next starts as soon as one ends, in the
  order the lines finished. Each run gets its own copy of what it receives.
- The Log says as each line arrives (`load_sales arrived: its run starts`), each Log line of a
  block run for a line carries that line (`[report] INFO: [line load_costs] …`), and the run
  history keeps every run's lines. While it runs, the Merger shows `done/N · k running` under
  it; after the run, each block after it shows how its runs ended (`✓ 2 ✕ 1`), and hovering
  it shows the last one's result, saying which line.
- A line that failed, or delivered nothing (`route has no run: it delivered nothing`), has
  no run after the Merger. When a run fails, the Merger's own **If one fails** (shown for this
  mode) says what happens, as for a Loop's items (see *If one fails* below): *stop* (as it is
  added): no new run starts, and the runs already going run to their end; *go on with the
  others*: the other runs all go; *try it again after the others*: as go on, then each failed
  run is tried again, from the block that failed. It tries again only its runs, never a line:
  a line is tried again by its Splitter's If one fails, and its run starts once it worked.
  Once every line has been dealt with, the Merger fails if a line or a run failed, listing
  them (`load_costs failed: …; report failed for line load_stock: …`), through its error
  output. In *stop*, what comes after its runs does not run; with the other two, the runs that
  worked pass on what they gave (a Merger that closes them gets `{line name: what that run
  gave it}` for those lines only), and its error output lists the failed lines and runs. After
  a fix, right-click the Merger > **Run from this block on,
  with the same inputs** (`taskloom run flow.yaml --from merge --inputs-from 12`) runs again
  only the runs that failed or did not run: the lines do not run again (their kept outputs
  are used), the other runs keep their results. When a block that feeds those runs from outside,
  e.g. `rates`, ran again since and gave something else, the Log says how many keep results made
  with what it gave before, and they stay marked **old ·**: run from `rates` to make them all new.
  On a block run once per line, Run only this
  block and Run from this block on are not offered yet: the menu says to right-click the
  Merger. **Run only this block** on the Merger runs it with the blocks it runs once per
  line (again only the runs that failed or did not run), not what comes after the Merger
  that closes them. Its setting **Runs again in** says in which order those runs go: *line
  order* (as it is added: top to bottom, where the lines reach the Merger on the canvas) or
  *the order the lines finished* in the run it carries on from. A run from the start always
  goes in the order the lines finish.
- Validate warns about a file path a block run once per line writes or copies to without a
  `{{placeholder}}` (each line's run would write over the one before), and refuses a block run
  once per line that takes from the end of one of the Merger's lines (connect it to the
  Merger's output instead). It works inside a Loop's box, and in the runs of another Merger
  set to each line as it finishes: the blocks after the inner one then run once per line of
  each.

### Loop: the blocks inside it, once per item

A **Loop** (`logic.loop`) is a box on the canvas around a set of blocks: the blocks inside it
run once for every item of the list arriving at its `items` input, as a small flow of their
own, in the flow's order (a Splitter's lines inside it run as anywhere). Add it from the
Blocks list (Logic) and drag blocks into its box; dragged out, they are no longer inside.
Moving the box moves its blocks; drag its bottom-right corner to resize it (never smaller
than its blocks). Deleting it keeps its blocks on the canvas; copying it copies them too. The
flow file says which blocks are inside with `inside:` and the Loop's name. For example:

```yaml
blocks:
  regions:
    type: logic.python
    config: {inputs: [], code: "output = ['north', 'south', 'east']"}
  each:
    type: logic.loop
    config: {at_the_same_time: 2}
  load:
    type: logic.python
    inside: each
    config: {inputs: [region], code: "output = region.upper()"}
  report:
    type: logic.python
    config: {inputs: [names], outputs: [], code: "print(names)"}
edges:
  - regions.output -> each.items
  - each.item -> load.region
  - load.output -> each.result
  - each.results -> report.names
```

- **items**: a list, or a table (one item per row, as a dict of its columns); anything else
  fails the Loop, saying it needs a list. An empty list runs nothing inside and gives `[]`.
- Inside the box, **item** gives each run its item and **index** its position, 1 to N:
  connect them to the blocks inside like any port. What reaches **result** is what the item
  gives back, and **results** is every item's result in the items' order (not the order they
  finished): above, `['NORTH', 'SOUTH', 'EAST']`. Its `done` fires once every item has run.
- Right-click anywhere inside the box, not on a block, line, text, Arrow or Box in it, for the
  Loop's menu; **Add text here** and **Paste** are at its end.
- **At the same time** (a whole number, 1 or more; 1 as the Loop is added) is how many items
  run at once: the next item starts as soon as one ends, in item order.
- Blocks outside may connect into blocks inside: the Loop starts once they are done, and each
  item gets its own copy of what they give. A block inside connects out of the Loop only
  through `result`: Validate refuses any other connection from inside to outside, naming it.
  A Loop may be inside another (Validate warns: its blocks run items × items times), and one
  of a Splitter's lines may be a Loop.
- While it runs, the box shows a progress bar and `done/N · k running`; the blocks inside
  show as running while any item runs them, and each of their Log lines carries the item,
  e.g. `[load] INFO: [item 2/3] …`. The Loop writes one Log line as it starts (`3 items, 2 at
  the same time`) and one as it ends. Afterwards each block inside shows how its items ended
  (`✓ 2 ✕ 1`), and hovering it shows the last item's result, saying which item it was. The
  run history keeps every item's Log lines.
- **A failed item**: an item fails when one of its blocks fails and no error output inside the
  Loop handles it. The Loop's **If one fails** then says what happens (see *If one fails*
  below). *Stop* (as the Loop is added): no new item starts, the items running finish, and the
  Loop fails, listing the failed items with their errors (`2 of 5 items failed: item 2 (load
  failed: …), item 4 (load failed: …); 1 not run`), through its error output; the blocks after
  its results are skipped, as after any failure. *Go on with the others* runs every item, and
  *try it again after the others* then tries the failed ones again. If some still failed, the
  Loop fails all the same, but its **results** holds the results of the items that worked (in
  item order; `[]` if none did), so the blocks after it run with them, and its error output
  lists the failed items. Stop cancels every running item at once; they show as stopped, not
  failed.
- **Running again**: once you have fixed the cause, right-click the Loop > **Run from this
  block on, with the same inputs** (`taskloom run flow.yaml --from each --inputs-from 12`).
  When the Loop did not finish all its items in that run (an item failed, Stop was pressed,
  Taskloom crashed or the PC lost power), it asks first, e.g. `each did not finish all its
  items in run #12: 3 of 10 done, 1 failed, 1 stopped, 5 not run.` **Carry on** (the default)
  runs only the items that did not finish, each from the block where it stopped: its blocks
  that worked there keep their results, and so do the items that finished. Where the list now
  has another item than in that run, that item runs from the start. **Run all again**
  runs every item from the start. **Cancel** runs nothing. Then what follows the Loop runs.
  When a block outside the Loop ran again since and gave something else, the question also says
  how many items keep results made with what it gave before: `2 of them keep results made with
  what rates gave before it ran again in run #14. Run all again makes them with the new.` If you
  carry on, the Log says it too, and the Loop and what follows it stay marked **old ·** until you
  run all its items again. (Nothing is said of a run made by an older version of Taskloom, which did
  not note what each item was made of.)
  Items that need you are counted after the failed ones (`1 failed, 2 need you`), and before
  either runs them again it asks about them (see Running again by hand under Flows).
  When every item finished, every item runs again, unasked. From a terminal, `--from` on a
  Loop carries on, and `--all-items` runs every item again (on any other block it is refused:
  `--all-items is for --from or --only on a Loop`); an item that needs you is not run again
  until you add `--repeat` or `--no-repeat` (see Running again by hand under Flows).
  **Run only this block** on the Loop (`--only`) carries on without asking, or, when every item
  finished, runs every item again; what follows the Loop does not run. After a crash, open
  the run first with Run history → **Load run state** (a crashed run shows as failed there),
  then run from the Loop. A block inside whose results were not kept (e.g. they held a
  password) runs again, and the
  Log says so (`load runs again: its results were not kept`). Run from here and Run only this
  block are not offered on a block inside a Loop yet: right-click the Loop.
- Validate also warns when a block inside writes or copies to a path with no `{{placeholder}}`
  (every item would write the same file), and when the Loop's results is connected but its
  result is not.

### If one fails: when an item, a line or a run fails

A Loop's items, a Splitter's lines and the runs after a Merger set to *each line as it
finishes* share one setting, **If one fails**, for when one of them fails. Below, an *item*
is any of the three, and a *try* is one attempt at an item.

- *Stop* (as the block is added): after a failure no new item starts, and the items running
  finish. The block fails; items that never started are shown as "not run".
- *Go on with the others*: a failed item never stops or delays another item. At the end the
  block says which items failed and why. The results of the items that worked go out on its
  normal output (a Loop's `results`, a Merger's `value`), and a list of the failed items with
  their errors goes out on its error output, so a flow can use the good part and report the
  bad part. The block still ends failed: with its error output connected, that is handled
  and the run succeeds; without, the run fails.
- *Try it again after the others*: as *go on with the others*, in rounds. Round 1: every item
  gets its first try. Once round 1 is fully done, round 2: every item that failed gets another
  try, in its original order, still at most N at once. Then round 3 for the items that failed
  again, and so on, up to **Tries** per item. Before its next try, a failed item waits
  **Wait**, counted from its own failure, or longer if the server asked it to wait longer
  (Retry-After); if the other items took longer than that, it starts at once. A later item
  never overtakes an earlier one that still waits. Every item always gets its first try:
  **Give up after** limits only the tries again, counted from the end of round 1. Once it is
  reached, no new try starts (a try under way runs to its end), and the items still failing
  are reported as in *go on with the others*. An item whose server asked for a wait that
  would end after that time is not tried again: `not tried again: the server asked to wait
  2 hours, which falls after the give-up time`.
- **Tries** (3 unless changed: a whole number, 1 or more, the first try included), **Wait**
  (1 minute unless changed; 0: as soon as the others have had their try) and **Give up after**
  (1 hour unless changed: a time over 0) always have a value, so it always ends: Properties
  refuses an empty Tries or Give up after (`Tries: write a whole number, 1 or more (without a
  limit it might never end)`). It shows them only for *try it again after the others*, with
  the worst case in one sentence under them, e.g. `Up to 3 tries per item; tries again for
  at most 1 hour after the first round.` Times are written as `30s`, `10m` or `2h`. In the
  flow file:

  ```yaml
  blocks:
    each:
      type: logic.loop
      config:
        at_the_same_time: 3
        if_one_fails: try it again after the others
        tries: 3
        wait: 1m
        give_up_after: 1h
  ```

- **A try again starts at the block that failed.** The blocks of that item that had already
  worked are not run again; their results are reused. A block an If sent nothing to stays
  skipped. A block that may change something outside (see Retry under Flows) is never run
  again in that item once it worked, or once its try may have happened with its `error`
  output connected, even when a block before it runs again: it keeps what it gave.
- **Not tried again**: an error that can never work (see Retry under Flows: a query the
  database refuses as wrong, a wrong password or a locked account, an HTTP answer from 400 to
  499 other than 408 and 429, a missing setting) is not tried again after the others either.
  An item whose block may already have done its work, that block's `error` output going to
  no block, **needs you**: it is never tried again, nor reported as given up or stopped, and
  with *stop* no new item starts after it. A block marked `safe_to_repeat: true` is tried
  again. An error in your own Python
  code (Python Code blocks, Local and Global reusable blocks) is not tried again after the
  others unless that block's own Retry is on. The Log says `not tried again: <reason>`.
- **A block's own Retry** still works and comes first: its attempts are part of one try. An
  item goes to the back of the queue only when its block has failed for good.
- **N at once**: no more than the Loop's or the Merger's **At the same time**, or the
  Splitter's **At most at once** (one after another: 1), ever run at the same time, tries
  again included, and no item ever runs twice at the same time. An item that is waiting (for
  its block's own Retry, or for its next round) does not take up one of the N places.
- **The Log and Run history** have one line per try, never one per second of waiting: which
  item, which try, why it failed, what happens next and when, e.g. `[item 2/5] try 1 of 3
  failed: load failed: …; tried again after the others, not before 14:05:09`, `[item 2/5] try
  2 of 3 worked`, `[item 4/5] try 3 of 3 failed: load failed: …; not tried again: it had its 3
  tries`. With *stop* or *go on with the others*: `[item 2/5] failed: load failed: …; no new
  item starts` (or `the others go on`). Once the give-up time comes: `gave up at 15:00:00
  (Give up after 1 hour): no new try starts; items 2 and 4 still failing`. An item that needs
  you says so in place of why it failed: `[item 3/5] needs you: the email "Sales" to
  ana@example.com may already have been sent at 09:02:13; the others go on`, `[item 3/5] try
  1 of 3 needs you: …; not tried again`.
- **What goes out**: with *go on with the others* and *try it again after the others*, the
  error output carries `failed`, one entry per failed item: `item` (for lines and runs,
  `line`: the line's name), `index` (from 1), `error` and `tries`, and for an item that needs
  you `needs_you` (what and when). With *stop*, the block passes nothing on but its error. The
  block's error says it too (`item 3 (send failed: …; needs you: … at 09:02:13)`), and with
  its `error` output going to no block it ends needs you.
- **Stop** ends any wait or round within 2 seconds. Unfinished items are shown as stopped, not
  as failed, and the Log says which, e.g. `stopped: items 2 and 3 stopped; 4 and 5 not run`.
  To run a Loop's unfinished items later, see **Running again** above.

## Checks

The **Checks** blocks check that what a flow is about to use is as expected, so a surprise
fails the flow clearly instead of flowing on. Each check is ticked to use it, and its **If it
fails** either fails the block (the default) or only warns in the Log. A `results` table has
a row per check (`check`, `outcome`: passed, failed or warned, and `details`), and the
block's error output carries `results` too.

### Check File: is the file there?

**Check File** (`checks.check_file`) checks a file, or the files matching a pattern in the
last part of its **Path** (`C:/inbox/sales_*.csv`, `~/exports/orders-*.parquet`), on this
computer (also network folders) or on the server of an SSH connection (**Path on**), as Copy
Files' paths are. A folder is not a file: it does not count as one found.

- **It is there**, always checked: at least one file is found. **If none is there**: fail the
  block (the default) or warn.
- **Not empty** (ticked in a new block): every file found has more than 0 bytes.
- **Modified since**: every file found was last changed at or after **Since**, an expression
  as an If's condition is, with the flow parameters: `today()` (the default),
  `now() - days(1)`, `today() - bdays(1)`. It is on the flow's clock (its time zone); a date
  is its midnight.
- **Size**: every file found is at least **Minimum** and/or at most **Maximum**, written with
  a unit: B, KB, MB or GB (1 KB = 1024 bytes, as Windows shows sizes), e.g. `1 KB` or
  `200 MB`. A size written another way is refused before the run (written with a
  `{{placeholder}}`, as the block runs).

With a pattern every check applies to each file found, and a failure names each file that
breaks it, with its size or time. The Log lists each file found with its size and when it was
last changed, then a line per check. Its outputs: `files`, the paths found (a list, as Copy
Files gives), and `results`.

To wait for a file that arrives late, set the block's **Retry** (its Retry and timeout box in
Properties): a failed check is checked again later, e.g. every 10 minutes, 6 times, before the
block fails. A check set to warn never retries.

```yaml
blocks:
  arrived:
    type: checks.check_file
    config:
      path: C:/inbox/sales.csv
      modified: true                # last changed today
      size: true
      minimum: 1 KB
    retry: {policy: fixed, delay: 10m, max_attempts: 6}   # waits up to 50 minutes
  load:
    type: data.read_file
    config: {path: C:/inbox/sales.csv}
edges:
  - arrived.files -> load.after
```

### Check Table: is the table as expected?

**Check Table** (`checks.check_table`) checks a table, e.g. the one a Read File just read, and
passes it on unchanged (its `table` output) only when no check set to fail the block failed.
DuckDB works each check out on the table's Parquet file, so the table is never read into
memory and tables of millions of rows are fine. A new block has **Row count** ticked, at
least 1 row.

- **Row count**: at least **At least** and/or at most **At most** rows.
- **Row count compared with the last successful run**: the rows differ by at most
  **Within %** (30 by default) from the rows this block passed on in the latest earlier run of
  the same flow in which it succeeded, as Run history shows (whatever that run's own status).
  With no such run it passes, saying there is nothing to compare with yet; its details name
  that run (`#12`) and its row count. Inside a Loop it is refused (Properties and Validate say
  so): a Loop's items have no single earlier row count.
- **No missing values**: in **In columns** (none listed: every column) a null is missing, and so
  is an empty text or one of only spaces with **Count empty text as missing** ticked.
  **Allowed**: at most a number of missing values (0 by default) or a percentage of the rows
  (`5%`), per column. Its details name each column over the limit, with its count.
- **Unique**: no value of **Key columns** repeats (several columns: together, e.g. `day, region`);
  a row missing one of them is left out. Its details say how many values repeat, with
  examples and their rows.
- **Columns and types**: each column of **Column types** (rows `Column: type`) is in the table, with
  its type: `text`, `int`, `float` (any number: an int column passes), `bool`, `date` or
  `datetime`, or no type for any. A missing column fails it, naming it; one stored with another
  type fails it, saying the type it has. A text column whose type is to be a number, a date
  or yes/no passes only if every value reads as one (missing values aside): numbers as Python
  and SQL write them (`1234.5`), dates `YYYY-MM-DD`, dates and times `YYYY-MM-DD HH:MM[:SS]`,
  yes/no `true`, `false`, `yes`, `no`, `1` or `0`. Otherwise it lists the values that do not,
  with how many rows have each, e.g. `'N/A' (12 rows, the first row 2), '1,234.5' (3 rows,
  the first row 3)`: at most 5 of them, saying how many more.
- **Values within a range or a list**: rows `Column=min..max` (an end may be left empty:
  `0..`, `..100`) or `Column=a, b, c`. Missing values are not counted here (No missing values
  counts them). A range on a number or date column compares numbers or dates; on a text
  column a range of numbers or dates reads its values as numbers or dates, and a value that
  does not read is not within it.
- **Freshness**: the latest value of **Date column** (a date or datetime column, or a text
  column of `YYYY-MM-DD` dates, read as dates) is at least **Latest at least**, an expression
  as an If's condition is, with the flow parameters: `today() - days(1)` (the default),
  `today() - bdays(1)`, `now() - days(2)`. Its details say the latest value found and the one
  expected.
- **Conditions every row must meet**: SQL conditions as DuckDB writes them, one per line (e.g.
  `amount >= 0` and `end_date >= start_date`), each checked on its own. A row where one is not
  true breaks it: false, or unknown because of a missing value (write
  `amount is null or amount >= 0` to allow missing ones). A condition that is not valid SQL,
  or names a column the table does not have, fails the block, naming it.

Each check's **If it fails**: fail the block (the default) or warn (a WARNING line in the Log;
the block succeeds and the table goes on). Every ticked check runs, also after one failed. A
failing check's details say how many rows break it and show up to 5 example rows: their row
numbers (from 1, in the table's order) and the values of the columns concerned. When checks
set to fail the block fail, the block fails with a message naming each of them with its
details. A check that cannot be checked as it is set up (a column not in the table, a
condition that is not valid SQL, a range end that is not a number or a date) fails the block
also when it is set to warn, as nothing was checked. The Log has a line per check: passed,
failed or warned, with its details. `results` has a row per ticked check: `check`, `outcome`,
`rows` (how many rows break it; empty for Row count, the comparison and Freshness) and
`details`; the error output carries it too.

```yaml
blocks:
  load:
    type: data.read_file
    config: {path: data/orders.csv}
  check:
    type: checks.check_table
    config:
      row_count: true
      at_least: 1
      compared: true                # within 30% of the rows of the last successful run
      missing: true
      missing_columns: [order_id, amount]
      unique: true
      unique_columns: [order_id]
      types: true
      types_columns:
        - {key: amount, value: float}
        - {key: day, value: date}
      values: true
      allowed_values:
        - {key: region, value: "north, south, east, west"}
      values_fails: warn            # only a warning in the Log
      conditions: true
      rules: [amount >= 0]
  totals:
    type: data.duckdb_sql
    config:
      inputs: [orders]
      sql: select region, sum(amount) as total from orders group by region
edges:
  - load.table -> check.table
  - check.table -> totals.orders
```

## Statistics

**Statistics** (`data.statistics`, in the Data group) shows the most useful statistics of a
table, as numbers and as charts. DuckDB works them out on the table's Parquet file, so the
table is never held in memory and millions of rows are fine. Missing values are counted,
never dropped: each statistic is over the values present, with the count of the missing ones
next to it.

- Tick the groups of statistics you want (all ticked in a new block); an unticked group's
  statistics and charts are left out:
  - **Overview**: the table's rows and columns, each column's type and missing values, the
    missing cells and the fully repeated rows (each the same as an earlier row in every column).
  - **Numbers**: mean, std (the sample standard deviation), min, 25%, median, 75%, max, sum,
    zeros and negatives; a histogram of each number column.
  - **Text**: the shortest and longest length and the 5 most common values with their counts;
    a chart of the 10 most common values.
  - **Dates** (dates, and dates with a time): the first and the last; a chart of the rows per
    day (per month or year over a longer span).
  - **Correlations**: Pearson's r between each two number columns, over the rows where both
    have a value; a heatmap of them with 2 or more number columns.
- **Columns**: the columns to describe and chart (none listed: every column but the Group by
  ones). **Group by**: optional columns to work the statistics out per group of: the report
  has a section per group, `stats` a row per group and column (the group columns first) and
  there is a chart of the rows per group. Rows whose group value is missing are a group too. A
  column that is not in the table fails the block, naming it, and so does a Group by column
  named as a column of `stats` (`column`, `type`, `count`, ...): rename it before the block.
  A number column holding NaN or an infinite value (e.g. from a division by 0) has no mean,
  spread or order: it fails the block, naming the column and how many it holds; make them
  missing or drop them before the block, e.g. in a DuckDB SQL block.
- **Custom statistics**: rows of a name = an SQL aggregate over the table, worked out by
  DuckDB (per group with Group by), e.g. `p95 = quantile_cont(amount, 0.95)` or
  `north_share = avg(case when region = 'north' then 1 else 0 end)`. One that is not valid
  SQL, or no aggregate (`amount * 2`), fails the block, naming it. For a statistic SQL does
  not say easily, work it out in a **Python Code** block and connect its output to the
  optional `extra` input: a dict (each key and value shown as a row) or a table, shown in the
  report under its own heading as it is.
- **Exact** (ticked by default): every statistic is exact. Unticked, distinct counts (also the
  overview's fully repeated rows) and percentiles are estimated, faster and with less memory
  on very big tables: the report shows each estimated value with ≈, and `stats` says in its
  `estimated` column which statistics of the row were.

The Log shows the report as Markdown: the overview, a section per ticked group with its numbers
as tables (per group with Group by), the custom statistics and the extra input, then each chart
as a picture. A column left without a chart is named, with why (only numbers, text and dates
get one, and a column with no values gets none). The charts are drawn on a light background,
also in the Dark theme: they are for emails too.

Its outputs: `stats`, a table with a row per column: its name and type, then the statistics as
columns (`count`, `missing`, `missing %`, `distinct`, `mean`, `std`, `min`, `25%`, `median`,
`75%`, `max`, `sum`, `zeros`, `negatives`, `shortest`, `longest`, `most common`, `first`,
`last`; min and max readable for every type, e.g. a duration as `48:00:00`), shown in Data
preview after a run (also after Run only this block); `charts`, the charts' PNG files, which
an HTML Template and Send Email show as pictures; and `custom`, a table of the custom
statistics (one row, or a row per group).

```yaml
blocks:
  load:
    type: data.read_file
    config: {path: data/sales.csv}
  summary:
    type: data.statistics
    config:
      group_by: [region]
      custom:
        - {key: p95, value: "quantile_cont(amount, 0.95)"}
        - {key: big_orders, value: "count_if(amount > 1000)"}
  body:
    type: reports.html_template
    config:
      names: {summary.stats: stats, summary.charts: charts}
      template: "<h2>Sales statistics</h2>{{stats}}<br>{{charts}}"
  mail:
    type: email.send
    config: {connection: mailer, to: [team@example.com], subject: Sales statistics}
edges:
  - load.table -> summary.table
  - summary.stats -> body.data
  - summary.charts -> body.data
  - body.html -> mail.body
```

## Detect Anomalies

**Detect Anomalies** (`data.detect_anomalies`, in the Data group) answers "is today's number
unusual?" for the numbers flows already produce: daily row counts, job durations, file sizes,
error counts. It marks the values of a table of numbers over time that are unusual for their
weekday or hour of day, each with a reason, e.g. `Mon 2026-11-02, server-a: rows 120,431; a
usual Monday is 30,000 (26,664.15–33,335.85)`.

What is usual for a point comes from the comparable earlier points of its series: by default
the same weekday over the last 8 weeks. Their median is the expected value, and their typical
spread is 1.4826 × their median absolute deviation from it (or, when that is 0, 1.2533 × their
mean absolute deviation from it): both equal the standard deviation for normal data, but one
past spike does not skew them as it would a mean. A value more than 4, 3 or 2 spreads from the
expected value (**Sensitivity** low, medium or high) is unusual. When the earlier values were
all the same, any other value is unusual, and its reason says they were all that value.

- **Date column**: a date or date and time column, or a text column of `YYYY-MM-DD` or
  `YYYY-MM-DD HH:MM[:SS]` values, read as such.
- **Number columns**: one or more, each checked on its own. A text column whose values all
  read as numbers is read as numbers.
- **Group by** (optional): one series per group, e.g. per server, each judged against its own
  history.
- **Pattern**: weekday (the default) compares a point with the earlier points of its series
  on the same day of the week; hour of day, with those at the same hour of the day (the dates
  need times); none, with all of them. Earlier means at an earlier date (day, for daily
  times): rows of the same date are never each other's history.
- **Compare with the last**: how many of the latest comparable earlier points make what is
  usual (8 by default, at least 4).
- **Sensitivity**: low, medium (the default) or high: 4, 3 or 2 spreads.
- **Only the latest** (ticked by default): only the points at the table's latest date are
  judged; the other rows get their expected value and range, for the chart, but an empty
  anomaly and reason. Unticked, every point with enough history is judged.

Properties and Validate refuse a block without a Date column or Number columns, or with
Compare with the last under 4. Nothing is guessed silently:

- A point with fewer than 4 comparable earlier points is not flagged: its reason says `not
  enough history: 2 earlier Mondays, 4 needed`, and the Log warns once per series, saying how
  many points. A missing number is not judged nor used as history (its reason: `missing
  value`), and the Log says how many there are.
- The Log warns of repeated dates in a series (each such row is still judged on its own; if
  one value per date is meant, add them up first, e.g. in a DuckDB SQL block), of gaps (dates
  missing at the series' usual step, but for the days of the week, or hours of the day, on
  which it never has a row, such as the weekends of a weekdays-only series) and, with Only the
  latest, of a series with no row at the table's latest date (it is not judged). A series'
  dates are taken in whole days (whole hours, minutes or seconds for dates mostly less than a
  day apart) for these and for what is earlier, so two runs on the same day are a repeated
  date, and run times that vary by some seconds or minutes are neither gaps nor behind; the
  gaps of dates a month or more apart, or without a regular step (one shared by at least half
  of the differences between consecutive dates), are not checked, and the Log says so.
- A column that is not in the table, a row without a date, or a text value of the Date column
  or a Number column that does not read fails the block, listing up to 5 such values with how
  many rows have each.

Its outputs: `table`, the input's rows and columns in the same order, plus for each number
column `<column>_expected`, `<column>_low` and `<column>_high`, then `anomaly` (true, false,
or empty when the row was not judged) and `reason`, shown in Data preview after a run (also
after Run only this block); `anomalies`, only the rows whose anomaly is true; `count`, their
number, for an If such as `value > 0`; and `charts`, a chart of each series (up to 12; the Log
names any left without one): its values as a line over the dates, the usual range shaded and
the unusual points marked in red, on a light background (also in the Dark theme: they are for
emails too). The Log shows how many rows were judged and how many are unusual, per series,
the reasons of the unusual points as a table, then each chart. It reads only the columns it
needs, and a series of 100,000 points takes a few seconds.

A Run Query of daily row counts per server, Detect Anomalies by weekday per server, then an
email with the anomalies and their charts only when there are some:

```yaml
blocks:
  counts:
    type: db.run_query
    config:
      connection: warehouse
      sql: select load_date as day, server, count(*) as row_count from loads group by load_date, server
  detect:
    type: data.detect_anomalies
    config: {date_column: day, number_columns: [row_count], group_by: [server], pattern: weekday}
  any:
    type: logic.if
    config: {condition: "value > 0"}
  body:
    type: reports.html_template
    config:
      names: {detect.anomalies: anomalies, detect.charts: charts}
      template: "<h2>Unusual row counts</h2>{{anomalies}}<br>{{charts}}"
  mail:
    type: email.send
    config: {connection: mailer, to: [team@example.com], subject: Unusual row counts}
edges:
  - counts.result -> detect.table
  - detect.count -> any.value
  - any.true -> body.after
  - detect.anomalies -> body.data
  - detect.charts -> body.data
  - body.html -> mail.body
```

## Reports and email

`examples/sales-report-email.yaml` builds a chart, an Excel file with a native Excel
chart and an email body with the chart and the table, and emails them. Emails are built
for desktop Outlook: table layout, CSS moved into `style=""` attributes, charts as inline images with
explicit sizes (never `data:` URIs or SVG), plus a plain-text version (one line per
list item). Headings, paragraphs, lists and table cells get their font and spacing inline;
a style you write yourself wins, over a table's built-in look too, property by property and
without `!important`: with `<style>td {padding: 15px; border: 1px solid black}</style>` in
the Template, every cell of `{{my_table}}` gets that padding and border and keeps the rest (the
dark header, the striped rows, numbers to the right). Your rules style what you show, not the
email's own frame: that `td` rule puts no border around the whole body. A Table look set in
Settings (see Table look below) is written on the cells, so it wins over your rules for what it
sets (a rule marked `!important` still wins), and your rules style the rest.

- **Chart**: `x_label` and `y_label` name its axes, e.g. column `store_id` shown as `Store ID`
  (empty: the column names; a pie chart has no axes).
- **HTML Template** composes the email body. Connect any number of outputs to its `data`
  input: Properties lists each one under Inputs with a name, at first its block's name (a
  name already taken, e.g. by another input or a flow parameter, gets `block_output`, e.g.
  `check_details`); change it there. The Template is HTML in which `{{name}}` shows an input
  or a flow parameter and `{{name:format}}` formats a number or date, e.g. `{{total:,.2f}}` or
  `{{day:%d %B %Y}}`; single braces are plain text (also in a `<style>` block), and `{{{{`
  gives a literal `{{`, e.g.
  `Hi {{input1}}, please see below the chart<br>{{chart}}<br>and below the table<br>{{my_table}}<br>thank you`.
  Each value is shown by its type: a table as an Outlook-safe table (at most **Max table
  rows**, 500 by default), a chart's picture inline, HTML from another template as it is, a
  list item by item, nothing for an empty value, and anything else as its text, escaped,
  where you put it. `{{name:html}}` puts text in as HTML instead, as it is, with the `<style>`
  block inside it applied, e.g. what `df.style.apply(colour, axis=1).to_html()` gives in
  Python Code; html applies only to text (and passes HTML from another template as it is):
  on a table, a number, a date, a list or a picture it stops the run. Enter makes no new line
  in the email: write `<br>`, and put a table or a chart between `<br>`s rather than inside
  a `<p>`. An empty Template shows every input in
  turn. A comment, `<!-- ... -->`, is a note for you: it is left out of the email, and a
  `{{name}}` in it shows nothing; Outlook's conditional comments (`<!--[if mso]> ...
  <![endif]-->`) and `<style>` elements are kept as written. A name the Template does not
  know, or a `{{` with no `}}` after it, is shown in red and stops
  Validate and runs; every connected block must deliver (after an If, the path not taken
  skips the template, and the email).
- **Formatting buttons** above the Template box (and every html code box): B, I, U, Heading,
  • List, 1. List, Link… and New line write Outlook-safe tags around the selection (`<b>`,
  `<i>`, `<u>`, `<h2>`, one `<li>` per selected line in a `<ul>` or `<ol>`, `<a href>`, `<br>`);
  each click is one Ctrl+Z. Enter alone makes no new line in the email: use New line.
- **Send Email** takes any number of body parts and attachments; `save_copy` also
  writes the email as an `.eml` file you can open in Outlook. Text is shown as written
  (HTML comes from HTML Template).

Notifications: set `notify_email`, `smtp_connection` and `notify_on` in Tools →
Settings. Scheduled runs then email you on failure (or success / skipped runs). A flow
can override this:

```yaml
notify: {when: [failure, success], to: [team@example.com]}
```

### Table Stylizer: a table styled for email

**Table Stylizer** (`reports.table_stylizer`) takes one table (its `table` input) and gives
it as HTML (its `html` output), styled as you set it: the font, colours, padding and borders
of the whole table, the header row, the body, the stripes and each column; number and date
formats; rules that colour cells or whole rows by their values; colour scales; and totals rows.
Send Email and HTML Template show it as a table. You set it up in Properties, over a sample of
your own data, without code, or take the look from a file you have.

**The sample.** Properties shows the first 50 rows of the table from the block before (from
the last run, or from the run you loaded), styled as the email shows them, and it changes as
soon as you change a setting. It reads only those rows, so a table of millions of rows is
fine; "Showing the first 50 rows" under it says when there are more. Then a condition you
write that reads other rows (a subquery, such as the highest value) is worked out on the rows
shown, and a note under the sample says so, as the email may mark other rows. Totals rows and
colour scales are not cut to the sample: they are worked out on the same rows as in the email,
so the sample's totals and colours are the email's. Before the first run it shows the column
names when the block before knows them, and otherwise says "Run the
flow once to see your data here". Ctrl + does not zoom it: it shows the table at the email's
real size. A line above it says what it shows: after a run, `Sample: the table from {{block}}
({{rows}} rows), as its last run gave it ({{date}}, {{time}}), laid out 900 px wide as in a
reading pane: scroll sideways for the rest.`, then how to click it; before the first run,
that the block before names its columns before it runs, or only `Sample`.

**Clicking the sample.** Click a cell or a header to select its column; Ctrl+click adds or
takes away a column, and Shift+click selects the columns between. A style bar shows beside
the selection. Its **Scope** says what you are styling (`Column: Success %`,
`The header row`, `The body`, `The stripes` or `The whole table`); change it to widen the
selection. The bar has Fill, Text colour, Bold, Line (underline or strikethrough) and Align
left, centre and right; on a number or date column also the number format and Excel's quick
buttons: $, %, 1,000 (thousands separator), .0→.00 (one more decimal) and .00→.0 (one
fewer). Pointing at Fill or Text colour names the colour the selection shows, Taskloom's own
look included: `none` for no fill, `as the table` for no text colour, `mixed` when the
selected columns differ. **More…** opens every other setting for the same selection.
Right-click the sample for **Add a rule for this column…**, **Hide this column**, **Clear
the look of** the column (its header text and Show stay), or to select the header row, the
body, the stripes or the whole table. The bar, More… and the menu change the same settings
as the form (its Table settings, Columns, Rules and Rows); each change is one step of Undo
(Ctrl+Z), and the email carries no mark of what was selected.

**What you can set**, for the whole table, the header row, the body or a column (a colour is
written `#rrggbb`):

- **Text**: a font from the list (Arial, Verdana, Tahoma, Trebuchet MS, Georgia, Times New
  Roman, Courier New, each written with fallbacks) or a name you type, of letters, digits,
  spaces and hyphens (e.g. Calibri or Segoe UI, which not every Mac has; a reader without
  it sees Arial); size (6 to 72 px); text colour and fill; bold and italic; one line: none,
  underline or strikethrough; case: as typed, UPPERCASE, lowercase or Capitalize Each Word
  (the text itself is changed, so every email program shows it the same); letter spacing
  (0 to 20 px) and line height (8 to 100 px).
- **Alignment**: left, centre or right (numbers go right unless you change it); top, middle
  (the default) or bottom.
- **Colours**: each colour button lists colours by name, each name the colour you see: Red,
  Orange, Yellow, Green, Blue, Purple, Black, Grey and White; the soft fills Light red, Light
  amber and Light green, with the dark text colour that goes with each; Taskloom's own table
  colours; and **Other colour…** for any other. The flow file keeps the colour as `#rrggbb`.
- **Padding** (0 to 50 px): top and bottom for the whole table, the header row and the body;
  left and right also per column. Table settings has one number for every side; when the sides
  differ (after an import, say) it reads `mixed`, with each side's value beside it, and a number
  typed there sets all four.
- **Borders**: a pattern (grid, lines between rows, outside only, or none), then width (0 to
  8 px), colour and style (solid, dashed, dotted or double) for each side.
- **Space between cells** (`cell_space`, 0 to 20 px, whole table): 0 (the default) is a grid
  whose cells share their lines. With more, the cells stand that far apart: with the pattern
  grid each cell has its own border; with lines between rows, a line under each row that breaks
  where the cells are apart; with outside only, one unbroken line around the table; with none,
  no lines. In the flow file: `table: {cell_space: 4}`.
- **Sizes**: a column's width (1 to 2000 px); the table's width (fit the text, or full
  width) and its position (left or centre).
- **Stripes**: the fill of the 2nd, 4th, 6th... rows, or none.
- **Wrap**, per column: Wrap text (the default; a line break in a value starts a new line) or
  Keep on one line, its header too: a column whose width is less than its text grows to fit it
  (spaces and line breaks become non-breaking spaces; a hyphen stays as typed, so a reader
  copies the same text, and the line does not break there).

Where two settings meet, the narrower one wins, in this order (weakest first): the whole
table, the header row or the body, the stripes, a column, a rule. On a header cell the header
row keeps its fill, text colour and bold (a coloured column does not recolour its header),
and the column gives its alignment and width. A setting made for the whole table reaches the
header row too, unless the header row sets it. A setting left unset starts from the Table look
in Settings where it sets one (see Table look below), else from Taskloom's own table look (a
dark header, grid lines, striped rows, numbers to the right), and the form shows its value.

**Importing a look.** **Import look from file…**, at the top of Table settings, takes the look
of a table from a file you pick, once: a `.css`, an `.html` (with its own `<style>` and a `.css`
its `<link>` names in its folder), an `.eml` or an Outlook `.msg` (its HTML body, also when
Outlook kept it inside RTF). The flow never reads the file again. The editor keeps working
while it reads, even a 20 MB page, and one Undo (Ctrl+Z) takes the import back. A file with
several tables asks **Which table?**, showing each by its header texts; a table that only lays
out the page around another one is not offered. The import sets the whole table, the header
row, the body and the stripes, each as most of their cells in the table's first rows have it,
and replaces what you or an earlier import set there; the columns, their order, the rules, Only
the first N rows and the empty table's text stay as they are. The space between the cells is
taken as a browser draws it, from `border-spacing`, else from `cellspacing`: none when the
borders are collapsed, also where the Table look in Settings sets a space, and 2 px when an
`.html` page or an email says nothing about it (a `.css` that says nothing leaves what the
Table look sets). A reference that says it has no borders (`border="0"`, `border: none`) or no
padding (`cellpadding="0"`, `padding: 0`) has none here either, whatever the Table look sets.
Nor has one that says its cells have no fill (`background: none`). Where a reference says what
fill the header row, the body or its stripes have, or that they have none, and gives the text
there no colour, the text is black, as a browser draws it. Properties then says
`Imported the look of report.html` and, under **Not taken:**, lists each thing left out with
why:

- what classic Outlook does not show: rounded corners, shadows, opacity, transforms,
  transitions, animations, filters, outlines, cursors, gradients, see-through `rgba()`
  colours, and hover, focus and text added before or after;
- pictures, a background picture too, and a look for some screens only (`@media`);
- what only one column, row or cell has (`a column's text-align is not guessed: set it on
  the column`): set it on the column yourself;
- the footer's own look, an empty cell's (`td:empty`), a fill, padding or border inside a cell,
  a `.css` rule naming an id alone (`#totals`), a table on the right, and the stripes of a table
  with one body row (with none, its body too);
- a font not on every PC: the first one in its font list that the Text list above offers is
  taken (`Calibri, Arial` gives Arial), else Arial stays;
- a value a setting does not take (a 12 px border, a 100 px font, 80 px padding), and a border
  around the table alone (its cells' borders are taken);
- the lines and the padding this table has where the reference has none to take: they are those
  of the Table look in Settings, else of Taskloom's own look (change them in **Borders** and
  **Padding**, or each side in **More…**);
- `line-height: normal` where the Table look in Settings sets a line height: that one stays;
- of the space between cells: what is past 20 px (20 is taken), a space down other than the one
  across (the one across is taken), and the doubled line of cells that touch and have a border
  each (cells here share one line);
- a stylesheet or picture on the web (`https://`, `//`, `http://`, an `@import` of one), which
  is never fetched, and a file outside the picked file's folder, which is never read.

A file with no table, no HTML body, that is not an Outlook message, or with nothing a table
here can have, changes nothing, and Properties says why, e.g. `Nothing imported from
notes.eml: it has no HTML body, so no table to take a look from.`

**Columns.** The **Columns** list has a row per column of the table: **Show** (untick it to
hide the column; at least one stays shown), **Column** (its name in the data) and **Header
text** (what its header shows; the name in the data stays the same, and settings and rules
go on using it). ▲ and ▼ move the selected column; **More…** opens its look and its format
right under the list.
Columns are matched by name: a setting or a rule naming a column the table does not have
fails the run, naming the setting or rule and the column. Properties keeps that setting and
marks it "not in this table".

**Number and date formats**, per column (the bar's format list, or More…). With none set,
whole numbers show as `1,234`, other numbers with 2 decimals and a thousands separator, dates
as `2026-12-08` (with `HH:MM` when there is a time) and true or false as yes or no. A text
value in a number column shows as it is.

- **General**: the number as it is. **Text**: the value as text.
- **Number**: decimals (0 to 10), rounded (as Excel does, the default) or cut; thousands
  separator on or off; marks `1,234.56`, `1.234,56` or `1 234,56`.
- **Currency**: as Number, with a symbol ($, €, £, ¥, or up to 8 characters you type) before
  or after the number; negatives as `-1,234.10` or `(1,234.10)`, with an "in red" tick.
- **Percent**: for values from 0 to 1 (0.955), or, with "already 0 to 100" picked, for values
  like 95.5; decimals as Number. Both show as `95.5 %`, with a space before the % sign.
- **Date**: `2026-12-08`, `08/12/2026`, `12/08/2026`, `8 Dec 2026` or `Dec 8, 2026`, with or
  without the time.
- **Custom**: a number format written as in Python: one `{:...}` field with text around it,
  e.g. `{:,.2f} kg`, `USD {:,.0f}`, `{:+.1%}` or `{:.2e}`; for a date, Python's date codes,
  e.g. `{:%d %b %Y, %H:%M}`. Write a brace of the text twice: `{{` or `}}`.

Rounding works on the number as written, as Excel does: 2.675 with 2 decimals shows 2.68 and
`{:.2f}` shows 0.125 as 0.13 (Python itself shows 2.67 and 0.12); cut, 1.13 stays 1.13.
Validate checks a custom format before the run and refuses, saying why: no field or more
than one; a field with an index or a name (`{0}`, or a name such as x between the braces),
or with `!r` or `!s`; a type other than `f`, `F`, `e`, `E`, `g`, `G`, `%` or `d` (`d` first
rounds to a whole number) or none, such as `n`, `x` or `s`; more than 10 decimals, or a
width over 40. A custom date takes only the codes that give the same text on Windows, Linux
and macOS: `%Y %y %m %d %H %I %M %S %p %B %b %A %a %j %%`, with names in English; others,
such as `%-d`, `%c`, `%x`, `%X` and `%Z`, are refused, saying why.

Validate refuses any other value typed into the flow file too, naming the setting: a colour
that is not `#rrggbb` (`red`, `#fff`), a size outside its range, a font name with anything
but letters, digits, spaces and hyphens (or `system-ui`), a choice that is not offered. Text
is never refused: cell values, column names, header texts, currency symbols and the
empty-table text always show as typed, so a `<b>` or a script in them shows as typed and
does nothing. Properties opens whatever number the file holds: a box that cannot show it says
what the file has, e.g. `2147483648: not 6 to 72` for a size or `true: not 0 to 50` for a
padding, and the file keeps it as written until you type another number there.

**Rules.** The **Rules** list styles cells by their values: **Add rule…** adds one on the
column selected in Columns (or right-click the sample: Add a rule for this column…), and a
click on a rule opens it. A rule has one or more columns and styles their cells, or the whole
row when the condition is met in any of them (also in a hidden column); it changes the fill,
text colour, bold, italic or line. **Column:** shows its columns; **+ column** lists the
table's other columns, and the one you pick is added to the rule. **When it is:** Above,
Below, Between, Equal to, Is empty, Is not empty, Is one of, or Write the condition
yourself; Above's and Below's value, and each end of Between, has an "included" tick; Is one
of takes its values separated by commas (its empty box shows `a, b, c`). **Reads:** says the
rule as a sentence, with its values in the column's format, e.g.
`Success % from 80.00 up to and including 95.00`; on a number column a line under it names
the column's number format (`Number, 2 decimals, rounded`), the number the rule tests. Under
it, **Check Table line:** shows the line of SQL it runs, as a Check Table condition is
written: `"success_pct" >= 80 AND "success_pct" <= 95`, and a line says an empty cell
matches only Is empty, so the rule leaves it as it is. **Edit SQL** switches the rule to
Write the condition yourself, with that line ready to edit, for what the list does not have
(dates, two columns at once: `"status" = 'FAILED' AND "retries" > 2`); a note under the
**Condition:** box says the rule styles the cells (or rows) where the line is true, and that
picking another kind goes back to picking. A condition is one expression: Validate refuses
one that DuckDB reads as more than one statement, saying
`a condition is one expression, with no ; ending it`.

The line runs through Check Table's own code (DuckDB), so it gives the same answer as Check
Table for the same data. It tests each number as the cell shows it, rounded or cut: 79.9999
shown as 80.00 meets "from 80" (pasted into a Check Table, the same line tests the stored
values). An empty cell matches only Is empty. A number rule on a column whose values are text
fails the run, naming the rule and the column, as Check Table does. When two rules match the
same cell, the lower one in the list wins for what both change, and each keeps what only it
changes; drag a rule by its ⋮⋮ in the list to put them in order.

**Colour scales.** On a number column, **When it is:** also offers **Colour scale**
(`kind: colour_scale`): in place of a condition and a style, the rule fills each cell of its
one column with a colour blended by the cell's number, as Excel's colour scales do.
**Colours:** 2 or 3, at first Excel's Soft red, Soft yellow and Soft green (`#f8696b`,
`#ffeb84`, `#63be7b`; **Back to Taskloom's own look** on a colour's button puts that place's
back);
**Lowest:**, **Middle:** (with 3 colours) and **Highest:** are each the lowest value, the
median or the highest value of the column, or a number you type (`low`, `mid`, `high`).
**Reads:** says `Success %: colour scale, Soft red → Soft yellow → Soft green`, and the list
shows the points it took, e.g. `fill blended: lowest 12, median 512, highest 2,315`. In the flow file:
`{columns: [success_pct], kind: colour_scale, colours: ["#f8696b", "#63be7b"], low: 0, high: 100}`.

- A cell at or below the lowest gets the lowest colour, at or above the highest the highest,
  and between them a blend of the two colours around it, channel by channel (red, green,
  blue), each rounded half up: halfway between `#000000` and `#050505` is `#030303`.
- The lowest, median and highest are of the rows the table shows (all of them, or the first N
  of Only the first N rows), by each number as its cell shows it, rounded or cut; the sample
  colours by the same rows, not only its 50. The median of an even count is the mean of the
  two middle numbers. When every number is the same, or there is one row, each cell gets the
  lowest colour.
- An empty cell gets no fill and keeps its own look (a stripe, say); a number column with no
  numbers runs and fills nothing. A cell holding nan or inf gets the highest colour and -inf
  the lowest (past every number, as DuckDB orders them), also when the ends are typed; the
  lowest, median and highest come from the other numbers.
- A scale changes only the fill, and a rule lower in the list wins over it.
- A scale on a text column fails the run, naming the rule, its kind and the column; the form
  greys Colour scale out there. Picking Colour scale for a rule keeps only its first column and
  gives Excel's three colours.
- Validate refuses a scale with fewer than 2 or more than 3 colours, a colour that is not
  `#rrggbb`, an end that is not a number, a typed lowest above the typed highest, a typed
  middle outside them or with 2 colours, more than one column, the whole row (`row: true`),
  and a key only another kind takes (`unknown setting 'a'`).

**Rows.**

- **Rows:** All rows (the default), or **Only the first** N rows (`first_rows`): a note under
  the table then says "Showing N of M rows". HTML Template's Max table rows (500) does not cut
  the Stylizer's table: it has all its rows unless you set this.
- **If the table is empty, show:** (`empty_text`) a table with no rows shows its header and
  one line, "no rows" unless you type another text here, e.g. `Nothing to report today`. An
  empty cell shows empty.

**Totals rows.** **Add a totals row** adds a row under the body, with `Total` in its first
column; **Remove the last** takes the last one away. Each totals row has a list under each
column: – (nothing), a metric, or a text you type. A number column offers Sum,
Average, Median, Minimum, Maximum, Range, Count of values, Count distinct, Count empty, Most
common, Standard deviation, Variance and Percentile… (its number from 0 to 100 beside it, 90 at
first, or type `Percentile 50`; as Excel's PERCENTILE.INC); a date column Earliest, Latest,
Count, Count distinct, Count empty and Most common; any other column Count, Count distinct,
Count empty and Most common. In the flow file:
`totals_rows: [{team: {text: Total}, sales: {metric: sum}, share: {metric: percentile, p: 50}}]`.

- A metric covers every row of the table, also with Only the first N rows (the note then reads
  `Showing 10 of 60 rows; totals cover all 60.`), and the sample shows the email's totals: the
  Sum of all 60 rows, not of the 50 it shows.
- It is worked out from the values as the cells show them, rounded or cut, in exact decimals
  (0.1 + 0.2 shows 0.30), and shown in the column's format, rounded half away from zero (a
  column of whole numbers with no format: a whole number); the counts show as whole numbers.
- Standard deviation and Variance are of a sample (n − 1, as Excel's STDEV.S and VAR.S), so
  with one value they show nothing. The median of an even count is the mean of the two middle
  values. A tie for Most common goes to the value first in the table. With no rows, Sum and
  the counts show 0 and the others nothing.
- Count empty counts the empty cells, and in a text column also those of only spaces, as the
  rules' Is empty does.
- A cell holding nan, inf or -inf shows it so. Sum, Average, Range, Standard deviation and
  Variance then follow the arithmetic of floating-point numbers, as DuckDB does: any nan gives
  nan, inf gives inf, inf with -inf gives nan in a Sum, the Range of inf and -inf is inf, and
  Standard deviation and Variance with any of them are nan. Minimum, Maximum, Median,
  Percentile and Most common use DuckDB's order: -inf below every number, inf above, nan above
  them all. Count of values and Count distinct count such cells (two nan cells are one distinct
  value); Count empty does not.
- A hidden column has no totals cell; a totals cell on a column the table lacks fails the run,
  naming it. Rules and colour scales neither style the totals rows nor count them.
- The totals rows are bold, with a line above them twice as wide as the table's border (at
  most 8 px), drawn even when the borders are none; untick **Line above them**
  (`totals: {line_above: false}`) to leave it out. Click a totals cell in the sample: the Scope
  is `The totals rows`, and its More… styles them (`totals` in the flow file).

**Where the HTML goes.** Connect `html` to Send Email's `body` to send the table as the
email, or to HTML Template's `data` to put it in a message, where `{{success}}` shows it
(the input's name: at first the block's name, changed under Inputs in Properties, as in the
example below). Every style is written on each cell,
so a template's own `<style>` rules do not change the Stylizer's table (only one marked
`!important` does). The output is the same in the editor's light and dark themes.

**What email programs show.** The block writes only styles from a short fixed list, on each
cell (`style=""`), and the table's width and position as the HTML attributes Outlook prefers.
The published support tables of caniemail.com give every item of the list as shown by
classic Outlook on Windows and by Outlook.com, which stands in for the new Outlook. Nobody has
opened real Outlook to check them yet: send yourself the test flow below and look. Dashed,
dotted and double borders have no entry in those tables; they are kept, and the test flow
shows them. Rounded corners, shadows, background pictures and transparency are left out:
classic Outlook does not show them.

**The example**: a success rate per team, green above 95, amber from 80 to 95 (both ends
included) and red below 80, with padding 15 px, font 15 px and 1 px black borders. In
Properties: in Table settings, Font 15, Padding 15, Borders 1 and Border colour black; in
Columns, Header text `Success %` for `success_pct`, then its More…: Format Number, Decimals 2
and the thousands separator unticked; in Rules, Add rule… three times: Above 95 with Fill
Light green (`Success % above 95.00`), Between 80 and 95 with both ends included and Fill
Light amber (`Success % from 80.00 up to and including 95.00`), and Below 80 with Fill Light
red (`Success % below 80.00`). So 99.2 is green; 95, 80 and 79.9999 (shown as 80.00) are amber;
72.5 is red; an empty cell has no colour. The flow file then holds:

```yaml
blocks:
  load:
    type: data.read_file
    config: {path: data/success.csv}    # columns team and success_pct
  stylize:
    type: reports.table_stylizer
    config:
      table: {size: 15, padding_top: 15, padding_bottom: 15, padding_left: 15, padding_right: 15,
              borders: grid, border: {width: 1, style: solid, color: "#000000"}}
      columns: {success_pct: {header: Success %, number: {format: number, decimals: 2, thousands: false}}}
      rules:
        - {columns: [success_pct], kind: above, a: 95, fill: "#c6efce"}
        - {columns: [success_pct], kind: between, a: 80, a_in: true, b: 95, b_in: true, fill: "#ffeb9c"}
        - {columns: [success_pct], kind: below, a: 80, fill: "#ffc7ce"}
  body:
    type: reports.html_template
    config:
      names: {stylize.html: success}
      template: "<h2>Success rates</h2>{{success}}"
  mail:
    type: email.send
    config: {connection: mailer, to: [team@example.com], subject: Success rates}
edges:
  - load.table -> stylize.table
  - stylize.html -> body.data
  - body.html -> mail.body
```

**The test flow**: one made-up table using every setting, sent to you, to see what your email
programs show (set your own Send Email connection and address).

```yaml
blocks:
  data:
    type: logic.python
    config:
      inputs: []
      outputs: [table]
      code: |
        import datetime
        table = pl.DataFrame({
            "id": [1, 2, 3, 4],
            "team": ["data platform ingest", "billing", "search", "reports"],
            "note": ["on time", "two\nlines", "", "late"],
            "share": [0.955, 0.81, 0.795, 0.5],
            "cost": [1234.5, -20.1, 0.125, 99.0],
            "day": [datetime.date(2026, 12, 8)] * 4,
        })
  stylize:
    type: reports.table_stylizer
    config:
      table: {font: Georgia, size: 14, color: "#1f2933", fill: "#ffffff", letter_spacing: 0.5,
              line_height: 20, align: left, valign: middle, padding_top: 8, padding_bottom: 8,
              padding_left: 12, padding_right: 12, borders: grid,
              border: {width: 1, style: solid, color: "#9aa5b1"}, cell_space: 4, width: full,
              position: center}
      header: {font: Segoe UI, size: 13, fill: "#2c5d8f", color: "#ffffff", bold: true, case: upper,
               letter_spacing: 1, border_bottom: {width: 3, style: double, color: "#1f2933"}}
      body: {valign: top, border_left: {width: 2, style: dashed, color: "#c00000"}}
      stripes: {fill: "#f3f6f9"}
      columns:
        id: {show: false}
        team: {header: Team, case: capitalize, wrap: one_line, padding_left: 20}
        note: {header: Note, width: 120, italic: true, case: lower, line: underline,
               border_right: {width: 2, style: dotted, color: "#2c5d8f"}}
        share: {header: Success, align: center, number: {format: percent, decimals: 1}}
        cost: {header: Cost, font: Courier New, number: {format: currency, symbol: €, symbol_at: after,
               marks: "1.234,56", negatives: brackets, negatives_red: true}}
        day: {header: Day, valign: bottom, number: {format: date, date: 8 Dec 2026}}
      order: [team, day, share, cost, note]
      rules:    # the lower rule wins: row 3's Success cell is red on its amber row
        - {columns: [id], row: true, kind: sql, sql: '"id" = 1', fill: "#c6efce"}
        - {columns: [note], row: true, kind: is_empty, fill: "#ffeb9c", italic: true, line: strikethrough}
        - {columns: [share], kind: below, a: 0.8, fill: "#ffc7ce", color: "#9c0006", bold: true}
      first_rows: 3
      empty_text: Nothing to report today
  mail:
    type: email.send
    config: {connection: mailer, to: [me@example.com], subject: Table Stylizer test}
edges:
  - data.table -> stylize.table
  - stylize.html -> mail.body
```

### Table look: one look for every table

Tools → Settings → **Table look**: **Edit…** sets the look of every table Taskloom writes on
this computer: the tables of Send Email and HTML Template, Taskloom's run notices, and whatever
a Table Stylizer leaves unset. Its window shows a made-up table (text, a number, a date, money)
that you style as a Stylizer's sample, with the style bar and More…: click the header row or
the body, and change the Scope (Whole table, Header row, Body, Stripes) to widen or narrow it.
It has no columns, rules or number formats, so its More… has no Format, Decimals or Wrap.

- **Import from a file…** takes the look of a `.css`, `.html`, `.eml` or `.msg` as the
  Stylizer's import does (see Importing a look above); what only some columns have is listed
  as not taken, as this table has no columns.
- **Reset to Taskloom's look** clears it.
- **Cancel** leaves the look as it was. **OK**, then **Save** in Settings, keeps it in
  `table-look.yaml` in the Taskloom folder (with Taskloom's own look, there is no file). OK
  pressed while a file is still being imported waits for it and keeps the imported look.

The look acts exactly as a Table Stylizer's own settings for the whole table, the header row,
the body and the stripes would, giving the same email: its whole-table fill reaches the header
row unless it sets the header row's, and a Stylizer's own settings win over it. In a Send Email
or HTML Template table it writes on each cell only what it sets, so an HTML Template's own
`<style>` still styles the rest, as with no look. The output is the same in the light and dark
themes. The file holds the Stylizer's look settings under `table`, `header`, `body` and
`stripes`, e.g.:

```yaml
# table-look.yaml
table: {font: Georgia, size: 14}
header: {fill: "#1f4e79", color: "#ffffff"}
stripes: {fill: "#eef3f8"}
```

A value Taskloom refuses there (written by hand, e.g. `fill: blue`) fails Validate, naming the
setting and the file, for a flow where a Send Email, HTML Template or Table Stylizer may get a
table: by a line into its `body`, `data` or `table` input from a block that may give one. A
flow that sends only text passes, and so does one whose message holds only a Python Code output
set to a value written out in its code (`stores = 42`). Validate cannot tell what a computed
output holds (`count = len(input)`), so such an output counts as a possible table. A run that
writes a table fails, naming the setting and the file; run notices still go out, in Taskloom's
own look. The window then opens on Taskloom's look and says why: OK, then Save, replaces the
file; Cancel leaves it as it is.

**Send to server…** in the window sends the look saved on this computer to Taskloom on your
servers, so the tables their runs write look the same: press OK and Save first (until then the
button waits, and its tooltip says so). It lists each SSH server connection with the state of
its table look, asked of each server as the window opens:

- **Same as this computer** (also when both have Taskloom's own look), **Different** or **Not
  sent yet**; the last two are ticked at first;
- **Could not connect:** and why;
- **Taskloom there is older than 0.47.0: update it first**, which cannot be ticked.

**Send** copies the look into the Taskloom folder of each server ticked, over its SSH
connection as the cards are sent (the password from the credential store, the server's host
key known), and shows their new states; a server it cannot reach is left as it was. After a Reset
here, a server keeping an earlier look shows Different, and Send gives it Taskloom's own. The
server's next run uses the look, so the same flow run there sends the same email as here. The
Taskloom command and folder on each server are those of the `keeper` setting for it, else
`~/taskloom/taskloom` and `~/.taskloom`.

## Schedules

```yaml
triggers:
  - schedule: {cron: "0 7 * * MON-FRI", misfire: run_once}   # 07:00 on weekdays
  - schedule: {every: 5 minutes}                             # every 5 minutes, from when it is switched on
  - schedule: {at: "2026-10-08 15:30"}                       # once
overlap: skip        # if the previous run is still going: skip | queue | allow
```

Add a **Schedule** block to the flow, connect it to the first block, set **When** in
Properties and save: saved flows with a Schedule block are listed in `scheduled.yaml`
(removing the block takes the flow off).

A schedule repeats in one of two ways:

- **Every N minutes or hours** (`every: 5 minutes`, `every: 2 hours`; in When, **Every few
  minutes or hours**) counts from when it is switched on: the moment the scheduler service
  first sees it as it is now (you save the flow with the service on, change its timing, tick
  Active again or schedule the flow again, or the service is turned on for the first time
  with it). Its first run is then, and the next ones every N after it, to the second:
  switched on at 10:00:14, every minute runs at 10:01:14, 10:02:14, ... Under the block, the
  countdown goes to its next run (its tooltip lists the next times, with seconds); until the
  service has seen it, it says it starts when the service picks it up. Turning the service
  off and on again does not move it: the times while it was off were missed (see `misfire`).
- **On the clock**: every hour at :MM, every day, weekday, chosen days or month at a time,
  and a cron line (`*/5 * * * *` runs at :00, :05, :10, ...), plus one time (`at`), to the
  minute or to the second (`2026-10-08 15:30:07`), as this PC's clock shows it: a run begins
  on a whole second, so a time with a fraction of a second is refused, and so is one written
  with a UTC offset (a time zone).

The **scheduler service** runs scheduled flows at their times. It is a program of its own
that keeps running in the background (its icon is in the tray), also while the editor is
closed, and notifies you about failed or skipped runs. It starts by itself when you save a
scheduled flow and when the editor opens with flows scheduled. The **Scheduler service**
button at the top right shows whether it is on or off; click it to turn it off (or **Turn
off the scheduler service** on its tray icon; see **Turning the service off** below): then
nothing new starts, and it does not start by itself (also not at login), until you turn it on
again. While it is off, a Schedule block says **scheduler service off** instead of its
countdown. On Windows, **Tools → Settings → Start the scheduler service when I log in** (or
`taskloom scheduler --at-login on`) puts a **Taskloom Scheduler** shortcut in your Startup
folder, which starts the service when you log in; no admin needed. It always starts the newest
Taskloom you have (see Updates on Windows). From a terminal or on a server: `taskloom
scheduler`.

When a newer Taskloom starts its scheduler service (the editor opening with flows scheduled, a
schedule saved, logging in, `taskloom scheduler`, or Help → Check for updates installing it)
while an older one's runs, the newer one waits and takes the service over by itself at a quiet
moment: no flow running or waiting its turn, and no scheduled time due in the next 2 minutes;
if none comes within an hour, right after a run ends. A run the old service started finishes,
and no scheduled time runs twice or is skipped; from then on, scheduled flows run on the newer
version. If you turn the service off while it waits, it does not take over. An older Taskloom
never takes the service over from a newer one.

One scheduler service runs every scheduled flow. Each run begins at its time, never before
it: when the time comes, the service starts the run's program, and the run begins as soon as
the program has loaded, a few seconds later; the Log says the run started at its time (from a
terminal: `taskloom run FLOW --start-at 2026-10-08T15:30:00` waits for that time). A run
whose schedule goes off while its program loads (the service turned off, Active unticked, the
flow taken off) does not begin, and nothing is recorded for it. Nor does one whose program has
loaded with no service on (the service was ended or crashed just before), or more than 2
minutes after it started (the computer slept while it loaded): that time is then a missed one,
as if the service had been off (see `misfire`). A program the service finds still loading more
than 2 minutes after it started is asked to stop, and the service decides that flow's times
once it has ended. Every run the service starts takes its time as
it begins, so a time runs once. If the service restarts before a run has begun (it was ended
or crashed, and started again), the run the earlier service started does not begin (nothing
is recorded for it): the service now on sees to that time itself, as one of its own runs, so
`overlap` and **Scheduled runs at once** count it. The service checks every second and then
rereads changed flow files, so a schedule applies within a second of saving it, without
restarting the service.

A new or changed schedule, or one turned back on (Active ticked again, the flow scheduled
again), starts afresh: its times before then neither run nor count as missed. A Schedule block
you rename is not a new one: it goes on from its last time, and its waiting runs still run.
One on the clock starts when you save it, also while the service is off: its times after you save it
that come while the service is off are missed times when the service is back, and follow
`misfire` like any others. An **Every N** schedule counts from when the service first sees it,
so it has no missed times before then. Saving a flow with a schedule off makes the service
forget that schedule, also while the service is off.

At each check, of the times that came since the previous check, only the most recent can be
on time, and only if it is less than 2 minutes late; the others were missed (the scheduler
service was off, the computer asleep, ...). `misfire` (**Misfire** on the Schedule block) says what runs of
those that came:

- `run_once` (the default): one run, for the most recent, on time or missed;
- `skip`: only the on-time one, if there is one; one **Missed runs skipped** notification
  says how many were missed;
- `catch_up`: a run for every one, oldest first, one at a time.

A run's parameters are computed for the time it was due (that is what `now()` means).

The rest of this section is about the cases where the scheduler might surprise you.

**More than 100 missed.** When a `catch_up` schedule has missed more than 100 times, the
scheduler service asks you first. A **Catch up missed runs?** window says how many times were
missed: the times more than 2 minutes late when the service found them. Choose **Run all of
them**, or **Run only the latest** with a number (100 unless you change it), and click
**Proceed**. With only the latest, the older times are not run: they count as missed, and a
**Missed runs skipped** notification says how many (plus an email, if the flow's
notifications include skipped runs). The window shows even when the editor is closed. Until
you answer, that schedule's missed runs wait, and so do its times that are not missed (the
one on time when the window opened, and those that come while the service is on and
checking); other flows run as usual. Those times are never dropped or counted as missed: they
run with the missed runs you chose, oldest first, one at a time. Times missed before you
answer (the computer slept, or the service was off) are missed times too: a new window, in
place of the first, says how many were missed in all, and your answer is about all of them.
If those missed runs are dropped before you answer (you change or turn off the schedule, or
choose **Stop now** for its flow), the window closes and asks nothing more.
If the service stops before you answer, it asks once when it is back, with the times missed
meanwhile. On a server, with no screen to ask on (`taskloom scheduler --headless`), the
latest 100 missed times run, oldest first, then the times that are not missed. The service's
log says how many were missed and how many of them are not run (the log is what the service
prints: `scheduler.log` in its Taskloom folder when your PC's keeper started it), and so does
an email if the flow's notifications include skipped runs.

**Overlaps.** If a flow's time comes while its previous run is still going, its `overlap`
decides what happens (in the editor: Flow settings, **If a scheduled run starts while the
last one is still going**). A run of the flow that you started yourself (**Run** in the editor,
or `taskloom run` in a terminal) counts as going too, while its program is going; clicking
**Run** yourself always starts at once, even while a scheduled run of the flow goes. `skip`,
the default, does not start the new run, and a **Run skipped** notification tells you; this is
decided at the time itself, so a run that ends a few seconds before the next time does not
hold that time up. A run of the flow that is waiting its turn counts as going: then the
notification says that the previous run is still waiting its turn. `queue` makes the new run
wait; it starts once the run going (also one you started) has finished. `allow` runs both at
the same time. A catch-up is the exception: the missed runs of a `catch_up` schedule always go
one at a time, even with `allow`.

If you start a run yourself while a scheduled run of the flow is still loading (its program
has started, and the run has not begun), `overlap` decides as the scheduled run begins: with
`skip` it does not begin, and you are told its time was skipped; with `queue` it waits until
your run has finished, then runs once; with `allow` both go. A scheduled run waiting its turn
(for a free slot, say) does not begin while your run goes either, unless `overlap` is
`allow`: it keeps its place, and runs once your run has finished.

**Runs at once.** **Scheduled runs at once** in Tools → Settings (`max_concurrent_runs` in
`settings.yaml`) limits how many scheduled runs go at the same time (runs you start yourself
do not count); unlimited by default. When that many are going, the next runs wait until one
ends, and they start in the order they came: a flow whose run has just finished does not jump
the line.

**Turning the service off.** If no runs are going, you are only asked to confirm. If some
are, a **Turn off the scheduler service?** window lists each flow with runs going, and you
choose for each one. **Let it finish** (the default): its runs going finish, and its runs
waiting their turn still run. **Stop now**: its runs going stop and are recorded as
cancelled, and its waiting runs are dropped (a run that does not stop within a few seconds is
forced to end, and is recorded as cancelled all the same). **Stop now** holds also when no
service is running as you click **Proceed** (it crashed meanwhile), and when you turn the
service on again before it has looked: the flow's waiting runs are dropped all the same, and
its runs going are stopped and recorded as cancelled. Once you click **Proceed**, nothing new
starts, and the service turns off when the last run you let finish is done; a run waiting its
turn of a flow you chose **Let it finish** still begins meanwhile. A run whose program the
service has started but that has not begun yet (it is still loading) is not listed, and it
does not begin, also if you turn the service on again while it is still loading; the one
exception is a run that waited its turn for a flow you chose **Let it finish**, which still
begins. For a flow
you chose **Stop now**, its time is dropped: it neither runs later nor counts as missed. For
the other flows its time is not lost: once the service is on again, it follows `misfire` like
any time that came while the service was off (less than 2 minutes late, it still runs, once).
**Cancel** keeps it on and changes nothing.
Flows not in the list keep their waiting runs: they are saved, and start when you turn the
service on again, also one whose program the service had already started as its turn came and
that had not begun. The tray icon's **Turn off the scheduler service** shows the same window.
From **Proceed**, the editor shows the service off, also while the runs you let finish go;
click the button to turn it on again before they are done, and it stays on: they go on, and
scheduled times run again.

**Waiting runs are saved.** Runs waiting their turn are saved in the run history: behind
their flow's run going, until fewer runs go than **Scheduled runs at once** allows, in a
catch-up, or for your answer about missed times. Each stays saved until it begins, and takes
its place then, only while the service that started it is on. However the service stops
(the PC restarts, the service crashes or is ended), they are not lost: when it is back, each
starts once, in the order they came, also one whose program had already started and had not
begun (that program does not begin then). A waiting run whose schedule you turn off or
change meanwhile is dropped: it would not run as it was. If only the service stops, the runs
it started go on by themselves (each run is a program of its own), and they count as going
once it is back: every run records itself in the run history as it begins, so also one that
began just before the service stopped. After a PC
restart, a run that was going has ended, and its program's number may be another program's
by then: a run records when it began (in a way no clock or time zone change alters), and it
counts as going only if its program began before that, so the service never waits for, or
stops, another program. A run whose program has gone is recorded as crashed, and you are told
(see below). A service that stops (other than by your turning it off) says how many runs it
leaves going; a run it started that has not begun yet is not one of them.

**One service per Taskloom folder.** Only one scheduler service runs for a Taskloom folder
(the folder that holds your settings and run history; normally a PC has one). Starting
another while one runs (clicking On, logging in, opening the editor, `taskloom scheduler`)
does nothing, so no scheduled run ever starts twice. The one exception is a newer Taskloom
version: it waits and takes over at a quiet moment (see above).

**Mistakes in the list of scheduled flows.** An entry in `scheduled.yaml` that is not a flow
file's path (an empty item or a number, e.g. after a hand edit) is left out, and you are told
once; the other flows listed run as usual. The same goes for a path no file can have (one with
a null character, which is what `\0` between double quotes means, or with a name over 255
characters) and for a folder's path: you are told why, and what to write, e.g.
`- C:\flows\nightly.yaml`, without double quotes.

**A drive that does not answer.** A scheduled flow whose file is on a drive that does not
answer (e.g. a network share while the network is down) cannot be read now. The editor goes on
meanwhile, unless that flow is open in a tab: then it can wait for the drive too. You are told once
it has not answered for 30 seconds, and the other scheduled flows start at their times. The
flow's times that come meanwhile are due when the drive answers again (over 2 minutes late,
they count as missed), and its runs waiting their turn keep their place. Turning the service
off works meanwhile too.

If `scheduled.yaml` cannot be read at all (e.g. a hand edit broke it), you are told, and no
scheduled flow starts until it is put right; the runs going go on. The editor saves it whole,
so the service never reads it half-written.

**A mistake in the settings.** If `settings.yaml` has a mistake (a setting Taskloom does not
know, **Scheduled runs at once** not a whole number, a keeper setting that is not a list of
servers), the service goes on without the settings: you are told once, until the file
changes, and meanwhile Scheduled runs at once is not applied and the keeper checks no server.

**A mail server that does not answer.** Emails are sent on their own, so a mail server that
does not answer (or answers slowly) holds nothing up: you are told that the email could not
be sent, and the service goes on.

**A run that crashes.** If a run's program stops unexpectedly (it crashed, or something
ended it), the run is recorded as crashed: it counts as failed, and its error says "crashed:
the run process stopped unexpectedly". You get a desktop message (for a flow named nightly:
**nightly crashed**), and an email if the flow's notifications include failures; also for a
run that was going when the service started again. The service and the editor (every 2
seconds, also while the service is off) both look for such runs: whichever finds one first
records it and tells you, once (the editor in a message window). A run the service did not
start (from the editor or a terminal) is only recorded.

**Clock changes.** Twice a year, daylight saving time (summer time) moves the clock. The
service counts in real time, so: an **Every N minutes or hours** schedule keeps its rhythm
(every 5 minutes stays 5 real minutes apart while the clock jumps); a time the clock skips
(02:30, the night 02:00 jumps to 03:00) runs right after the jump; and a time the clock
shows twice (the night it goes back) runs once, the first time. The jump forward does not
count as time the service was off: no run is called missed because of it.

## Servers

Add an SSH connection (Tools → Connections) and use the Servers and Files blocks.

**Copy Files**, **Move Files** and **Delete Files** work on this computer (its folders and
network folders, e.g. `\\fileserver\share`) and on servers. For each path, Properties shows
where it is, **This computer** or one of your SSH connections (**Source on**, **Destination
on**, **Path on**), with the path in its own field:

- **Source** (and Delete's **Path**): a file (`C:/data/sales.csv`, `~/outbox/sales.csv`), a
  folder with everything in it (`C:/data/reports`), or a pattern in the last part
  (`~/logs/*.log`). Delete Files deletes a link, never what it points to.
- **Destination**: a folder, ending with `/` (`~/incoming/`): what is copied goes into it, a
  folder with its name; or, for one file, its new name. Missing folders are made.
- **Overwrite** (on unless you untick it) replaces a file already there; off, nothing is
  copied if any file is already there (one its own earlier try put there does not count),
  and the block fails.

They go file by file. Each file is copied to a hidden `.<name>.taskloom-part` beside its
target and put in place once complete, so a copy that fails leaves no half file there.
Move Files deletes each source right after its copy (a folder once its files are moved). A
block that fails part way says which files it did (`part done: 1.csv and 2.csv moved`), and
its next try does only the rest. Each file is noted in the run's folder as soon as it is done,
so after a crash, carrying on by hand also does only the rest.

```yaml
fetch:
  type: files.copy
  config: {source_server: appserver, source: "~/outbox/*.csv", destination: "inbox/"}
clean:
  type: files.delete
  config: {server: appserver, path: "~/outbox/*.csv"}
```

A path written the old way, `connection:path` (e.g. `appserver:~/app/`), is refused, saying
what to change: choose the connection where the path is, and write the path alone.

An app watchdog is a flow: Health Check (URL and/or PID file) → `unhealthy` →
Start Remote Process → Health Check, scheduled every few minutes.

**Start Remote Process** runs your command as you would type it (`cd app && ./run.sh >>
app.log 2>&1` is fine; no need for `nohup` or a final `&`), keeps track of it, and checks
it is still running a few seconds later. For a command that does its job and finishes
(e.g. a script that starts a service), untick `must_keep_running`. **Stop Remote Process**
stops the app and everything it started, forcing whatever has not stopped after `grace`.

On a server without root or crontab, run `taskloom scheduler --headless` there and
list the server in the `keeper` setting (Tools → Settings) on your PC: your
scheduler checks it every 5 minutes and starts it again after a server reboot, or replaces
it once it has hung (stopped checking): it stops the process that holds that Taskloom
folder's `scheduler.lock`, found through `/proc` or `lsof` on the server, and no other. If
it cannot, it tells you why.

### API Request: a call to a web API

**API Request** (`servers.api_request`) calls a web API as Postman's Send does (with Python's own
HTTP library: nothing else to install). Its settings come in groups in the order of Postman's
tabs, a line above each group in Properties:

- **Method** (GET unless you choose POST, PUT, PATCH, DELETE, HEAD or OPTIONS) and **URL**,
  with its `?query` if it has one.
- **Params**: a table of names and values, each with a tick; the ticked rows are added to the
  URL's query in their order, encoded as a URL needs. Typing a query into the URL fills Params,
  and changing Params changes the URL Properties shows. Add a row by typing `name=value` in the
  line under the table; empty a name to remove its row. The flow file keeps the URL without its
  query and each row as `{key: page, value: "2"}`, with `on: false` for a row not ticked.
- **Auth**: none, **Basic** (a user name and password, sent with the request), a **Bearer
  token**, an **API key** in a header or in the query (its **Key name** is the header's or the
  parameter's), or **Digest** (in answer to the server's challenge). The password, token or key
  is a card's row: **Stored secret (name)** names it as CARD.key, e.g. `ORDERS.token` (store it
  with `taskloom secret set ORDERS.token`); its value is never in the flow file, the Log or the
  run history. A run whose card, key or value is missing stops before its first block, naming
  each one and how to store it. Auth's header replaces one of the same name in Headers.
- **Headers**: a table as Params (add a row as `Name: value`). A value `secret:CARD.key` sends
  that row's value, e.g. `X-Api-Key: secret:ORDERS.key`: the key itself is never in the flow.
- **Body**: none, **JSON**, **text** or **XML** (written in **Content**; JSON is checked before it
  is sent), a **form (url-encoded)** (its **Form** table), **multipart form-data** (its
  **Parts**: a part ticked **File** sends the file its value names) or a **file** sent as it is.
  Each sets its Content-Type, unless Headers has one. Placeholders work in Content as in every
  setting; the single braces of JSON are plain text: `{"region": "{{region}}"}`.
- **Response as**: **automatic** (JSON read into dicts and lists when the server says it is
  JSON, text otherwise, as its charset says), **text**, **table** (the answer must be a JSON
  list of records, an object per row; anything else fails it, saying so) or **file** (saved
  as it came to **Save to**; the output is that path).
- **Statuses that count as success**: `200-299` unless you write others, e.g. `200-299, 404`.
  One that is not a status nor a range of them is refused before the run starts.
- **Follow redirects** (ticked unless you untick it): unticked, the redirect is the answer. A
  redirect to another host (or scheme or port) is followed without the Authorization header
  and the headers that carry a stored secret (an API key, a header written `secret:CARD.key`), as
  curl and Postman do.
- **Certificates** are checked against the system's store; **CA certificate file** adds an
  authority to trust (e.g. your company's), and **Don't verify certificates** checks none, which
  the Log warns about on every run. Requests go through the proxy `HTTPS_PROXY` or `HTTP_PROXY`
  names (but to the hosts `NO_PROXY` lists), or else through the system's proxy settings.
- **Retry and timeout** as for every block. Without a Timeout (its box reads `60 s without an
  answer`) it gives up on a server that
  sends nothing for 60 s (`no answer from api.example.com:443 within 60 s`), never on one that
  keeps sending, e.g. a long download. A Timeout, e.g. `30s`, replaces the 60 s and is also
  the limit for the whole request. When the server answers 429 or 503 (to GET, HEAD and
  OPTIONS, any status from 500 to 599) with a Retry-After, Retry waits what it asks if that
  is longer than its delay; an item of a Loop gives its place to the next meanwhile, and Stop
  ends the wait. Retry waits at most an hour: `not tried again: the server asked to wait 2
  hours, more than the 1 hour a block's own Retry waits` (a Loop that tries it again after the
  others may still do so later). A POST, PUT, PATCH or DELETE answered with another status
  from 500 to 599 may have been carried out: it needs you (see Retry under Flows).

`{{name}}` placeholders work in the URL, Params, Headers and Content. Its outputs are `response`
(as Response as says), `status` (a number), `headers` (a dict; a `Set-Cookie` header shows as
`***` in the Log, the results and Data preview, as a stored secret does, while the blocks after it
get its value) and `done`. Its `body` input, when
connected, is what it sends instead of its Body (which is then none; Properties says so): a dict
or list as JSON, a table as JSON records (an object per row), text as it is.

A status that does not count as success fails the block, and its `error` output carries `error`,
`status`, `headers` (its `Set-Cookie` as `***`, as the error output's values hide every secret)
and `body` (the answer's text) for the blocks that handle it; so do a server
that cannot be reached (naming it, e.g. `could not reach api.example.com:443: …`), a Timeout and
an answer that says it is JSON but is not. The Log says what was sent and what came back, never
a secret: `GET https://api.example.com/v1/orders?status=open`, then `200 OK: 5120 bytes in 84 ms`.

**Run only this block** (right-click it) is Postman's Send: its response shows in Data preview.
**Copy as cURL** (right-click it) copies the request as a curl command (as bash reads it), its
placeholders filled in with the flow's parameters and each stored secret shown as `<hidden:
secret CARD.key>`: put the secret there to run it in a terminal.

**Import from cURL**, at the top of its Properties, does the reverse: paste a curl command into
its box (coloured as code: options, quoted strings, the URL), as an API's documentation or a
browser's Copy as cURL writes it, for bash (`\` at a line's end, `'…'`, `"…"`, `$'…'`) or for
Windows cmd (`^` at a line's end, `^"`, `\"`), and click **Fill in**. It fills the request:

- the Method from `-X`/`--request` (else POST when it sends data, HEAD with `-I`/`--head`, GET);
  the URL (also `--url`), its query into Params;
- Headers from `-H`/`--header`, a Cookie header from `-b`/`--cookie`, User-Agent and Referer from
  `-A`/`--user-agent` and `-e`/`--referer`;
- the Body from `-d`/`--data`/`--data-raw`/`--data-binary`/`--json`: JSON (as the command has it)
  when it is JSON, else text (with curl's `Content-Type: application/x-www-form-urlencoded` unless
  a header gives one), or a file with `@path`; `--json` also adds its two JSON headers.
  `--data-urlencode` makes a url-encoded form, `-F`/`--form` multipart Parts (`name=@path`: a
  file); with `-G`/`--get` the data goes into Params instead;
- Auth from `-u`/`--user` (Basic) or an `Authorization: Bearer` header (Bearer token);
- Don't verify certificates from `-k`/`--insecure`, Follow redirects from `-L`/`--location`, the
  Timeout from `-m`/`--max-time` (in seconds); `--compressed` needs nothing.

The secrets it recognises never go into the flow: for a `-u` password, a Bearer token and each
header named like a secret (Authorization, or with token, key, secret or password in its name,
e.g. `X-API-Key`), Fill in asks the card's row to store it in, as CARD.key, suggesting one, and
stores the value there; the block uses it by that name (a header as `secret:CARD.key`).
Anything else in the command, such as a key in the URL's query or in the data, is filled in as
written. When the block's request is
filled in already, a box says what Fill in replaces and asks: **Approve**, or **Cancel**, which
changes nothing. The request is replaced as a whole, API Connection included (what the command does
not give is left empty; Follow redirects, Don't verify certificates and the Timeout change only
with `-L`, `-k` and `-m`), in one step for Undo. Then it says what it filled and lists what it could not use (an
option it does not read, a second URL); text that is not a curl command is refused, saying so.
Single braces are plain text, so they are sent as they are.

**API Connection**: none (everything is set in the block), or an API connection (Tools →
Connections, New…, Web API): its **Base URL**, **Auth** with its stored secret, the headers
every request sends and its certificate settings. With one chosen, Properties shows what it gives
(change it in the Connections window); the block's URL is then whole, or relative to the base URL
(with `https://api.example.com/v1`, `/orders/{{id}}` calls `https://api.example.com/v1/orders/7`), and
the block's own Headers are added to the connection's, the block's winning on the same name
(Properties says which of the connection's it replaces). For example, today's open orders saved as
a file, then a report of them sent:

```yaml
# orders-report.yaml
params:
  day: {type: date, expr: "today()"}
blocks:
  start: {type: trigger.manual}
  orders:
    type: servers.api_request
    config:
      connection: shop
      url: /orders
      params: [{key: status, value: open}, {key: day, value: "{{day:%Y-%m-%d}}"}]
      response_as: table
  save:
    type: data.write_file
    config: {path: "out/orders_{{day:%Y-%m-%d}}.csv"}
  report:
    type: servers.api_request
    config:
      method: POST
      url: https://reports.example.com/api/uploads
      auth: Bearer token
      secret: REPORTS.token
      body: JSON
      content: '{"day": "{{day:%Y-%m-%d}}", "file": "orders_{{day:%Y-%m-%d}}.csv"}'
edges:
  - start.start -> orders.after
  - orders.response -> save.table
  - save.file -> report.after
```

```yaml
# in connections.yaml
shop:
  kind: api
  base_url: https://api.example.com/v1
  auth: Bearer token
  secret: "secret:SHOP.token"
  headers: [{key: Accept, value: application/json}]
```

### Session: API Request blocks that share cookies

A **Session** (`servers.api_session`) is a box on the canvas, drawn as a Loop's, around API
Request blocks: like a `requests.Session`, the API Request blocks inside it share one set of
cookies during a run. The cookies a response sets (a login's, say) go with the requests after
it inside the Session, by the domain and path rules of cookies: a cookie set for `/account`
goes with the calls to `/account/...` on that host, not with other paths nor other hosts, and
one a response sets for another domain is not taken. API Request blocks outside any Session
keep no cookies from one block to the next. Add it from the Blocks list (Servers) and drag
blocks into its box, as for a Loop; the flow file says which blocks are inside with
`inside:` and the Session's name. Nothing is connected to the Session itself: the blocks
inside are connected to each other and to blocks outside as anywhere, and other blocks may be
inside too (they run as usual). For example, a login, then a call that needs its cookie:

```yaml
blocks:
  start: {type: trigger.manual}
  shop: {type: servers.api_session}
  login:
    type: servers.api_request
    inside: shop
    config: {method: POST, url: "https://api.example.com/login"}
  orders:
    type: servers.api_request
    inside: shop
    config: {url: "https://api.example.com/orders"}
edges:
  - start.start -> login.after
  - login.status -> orders.after
```

- After each request inside it, the Log lists the cookies the session holds, by name and
  domain, never their values: `session shop's cookies: sessionid (api.example.com)`. The run
  history keeps those lines.
- Every run starts its session with no cookies: they are not kept from one run to the next.
  A Session inside a Loop gives each item a session of its own (the items of a Loop inside a
  Session share its cookies). A Splitter's lines inside a Session share its cookies, also when
  they run at the same time.
- **Running again**: Run only this block and Run from this block on, on an API Request inside
  a Session (`taskloom run flow.yaml --only orders --inputs-from 12`), start with the cookies
  the session held after the newest run of the blocks before that block (so after the login
  was run again on its own, the new login's), kept with the results of the run they carry on
  from (as its outputs are, in the Taskloom folder's runs, never in a file next to the
  flow): a later call runs again without logging in again, and the Log says the cookies come
  from run #12. A Loop, a Splitter or a Merger whose requests are inside the session starts,
  run again, with the cookies the session held before the first of them, and an item that goes
  on from the block where it stopped with those the session held there. If the server has
  ended the session since, that call fails with what the server answered (e.g. 401): run the
  flow again from the login.
- A Session shares cookies only: the base URL and the authentication belong to an API
  connection.

## Updates on Windows

In the Windows Taskloom (the zip's `taskloomw.exe`), **Help → Check for updates…** asks
Taskloom's GitHub releases for the newest version. Taskloom never checks by itself: nothing is
asked or downloaded until you click it. With the newest version already, it says so. If a newer
one is out, it names it and asks **Install?**, and **Yes** downloads `taskloom-windows-amd64.zip`,
with a progress bar and **Cancel**, while you go on working in the editor, and unpacks it into
a folder of its own, `%LOCALAPPDATA%\Programs\Taskloom\<version>` (a version already there is
used as it is). No admin rights are needed.

The download comes only from Taskloom's GitHub releases, over HTTPS, and is checked whole
before it is used: its size, its checksum (when GitHub gives one), that it unpacks as it was
packed, that it holds `taskloomw.exe` and a `VERSION` naming that version, and that the disk has
room for it. An update that fails (no internet, a download cut off or damaged, a full disk)
changes nothing: a message says what went wrong, and the version you have keeps working.

Once it is installed, Taskloom asks **Restart Taskloom now with version …?** (the version it
installed). **Yes** closes the editor as usual (Cancel on a question it asks then, e.g. about
a flow not saved, cancels the restart) and opens the new version's editor, with your flows and
loaded run states back; reopening starts no flow. While a flow you started from the editor is
still running, a window says Taskloom restarts when it ends, with **Cancel**. **No** keeps this
editor open until you close it.

Your settings, connections, schedules and Run history are in your Taskloom folder
(`~/.taskloom`, see Your files) and your passwords in Windows Credential Manager, not in the
program folder, so the new version has them all. Flows stay where you saved them.

**Start menu and Startup.** Tools → Settings has, on its **Windows** row, **Add Taskloom to the
Start menu** (a **Taskloom** entry that opens the editor) and **Start the scheduler service when
I log in** (a **Taskloom Scheduler** entry in your Startup folder; see Schedules). Both are
shortcuts in your own Start menu folder: no admin needed. Each is there only while you have it
ticked, and keeps the Taskloom folder it was made for. Both always start the newest Taskloom:
an update points them at the new version at once, and a newer version you unzip by hand points
them at itself the first time it starts, whatever starts it (the editor, `taskloom scheduler`,
any command). An older version never takes them back. If one points at a folder that is gone,
the next Taskloom start points it at itself and says so. The Startup script earlier versions
made (`Taskloom Scheduler.cmd`) is replaced by the shortcut the first time this version starts.

A Taskloom pinned to the taskbar is not changed by an update: the pin is Windows' own copy of
the shortcut, so it goes on starting the version it was pinned from (and nothing, once that
version is removed). Start Taskloom from its Start menu entry instead, or pin it again from
there after an update.

**Older versions.** Each start of the Windows Taskloom removes the older versions Taskloom
installed itself, once nothing runs from them (one in use is tried again at the next start). It
keeps the version it was updated from and one an entry still starts. It never removes a folder
you unzipped yourself, and keeps one that holds a flow a schedule runs or a file of yours,
saying so. While the drive of a scheduled flow does not answer, it cannot tell where that flow
is, so it keeps them all and names the flow; a later start removes them.

**The scheduler service.** If the scheduler service is running and you have not turned it off,
an update starts the new version's service at once, and it takes over at a quiet moment (see
Schedules); from then on, scheduled flows run on the new version.

## Checking flows after an update

Each version can check your flows for what it can fix and what needs you: **Tools → Check
flows…** (the open and scheduled flows; it also runs by itself the first time a new
version starts), or `taskloom check [FLOW…]`. It fixes an older flow format, a block's
settings saved by an older version of that block, settings a block no longer has,
connections to blocks, inputs or outputs that no longer exist (e.g. after renaming an
output) and connections listed twice, and adds a Manual Start (connected to its first
blocks) to a flow without a start block. **Back up and fix** (or `--fix`) first copies each
flow into `backups/` in your Taskloom folder. Anything else it finds is listed for you to
fix; a problem of an off block is listed as a warning, which runs do not stop for. In the
editor, a scheduled flow whose file cannot be read now is listed too, with why: one on a drive
that has not answered after 3 seconds holds up neither the editor nor the other flows.

## Your files

Everything per-user lives in `~/.taskloom` (or `$TASKLOOM_HOME`, or the folder that
`taskloom --home FOLDER` names), the Taskloom folder:

| File | Purpose |
|---|---|
| `connections.yaml` | Connections: databases (a JDBC driver, URL, jar and properties), servers (SSH), mail (SMTP), web APIs |
| `settings.yaml` | `calendar`, `keep_runs_for`, `java_home`, `max_concurrent_runs`, `keeper`, notifications |
| `calendars/<name>.yaml` | Holidays: `base: US`, `add: [...]`, `remove: [...]`, `weekend: [sat, sun]` |
| `table-look.yaml` | The Table look in Settings: the look of every table Taskloom writes here (no file: Taskloom's own) |
| `blocks/*.py` | Your own blocks, listed under **User Created** in the blocks tree; same `type_id` as a built-in replaces it |
| `history.db` | Every run, block result and log line |
| `editor.ini` | Editor preferences, the flows you had open, and the name and email you commit with |
| `scheduled.yaml` | Flows the scheduler runs |
| `known_hosts` | SSH server keys trusted on first connection |
| `python-env/` | Your Python environment for Python Code blocks (unless `python_env` points elsewhere) |
| `recovery/` | Autosaved copies of unsaved flows |
| `backups/` | Flows as they were before Check flows fixed them |
| `crash.log` | What happened if the editor ever stopped unexpectedly |

```yaml
# connections.yaml
warehouse:
  kind: jdbc
  driver: com.example.jdbc.Driver
  url: "jdbc:example://db.example.com/default"
  jars: [C:/drivers/example-jdbc.jar]
  properties: {user: me, password: "secret:WAREHOUSE.password", queryTimeout: 600}
```

Store the password with `taskloom secret set WAREHOUSE.password` (see Credentials). JDBC needs
Java; set `java_home` in `settings.yaml` (or `JAVA_HOME`) if it is not found. A database
connection's `login_timeout` is its Login time limit, in whole seconds (30 unless set), e.g.
`login_timeout: 60`; `taskloom connection test warehouse` logs in within it too.

Runs are kept for `keep_runs_for` in `settings.yaml`: a number and `days`, `months` or
`years`, e.g. `18 months` or `90 days` (5 years by default), unless their start blocks say
otherwise (below). As a run ends, every run to let go is deleted: its history, block results
and logs, and its folder in `runs/` with its files. A run still going is never deleted, and a
re-run keeps the tables it reused from an older run. Tools → Settings shows it, with how much
space the runs take now.

Each start block (Manual Start, Schedule) says how its runs are kept, in Properties →
**Keep runs**: **As in Settings** (the default: for `keep_runs_for`), **All of them**, **The
last N** (e.g. the last 100 runs of an every-minute schedule), or **For a time** (a number of
days, months or years, longer or shorter than `keep_runs_for`); and with **Always keep failed
runs** ticked, a failed run is kept whatever the choice. In the flow file they are the block's
`keep: all`, `keep: last 100` or `keep: 18 months` (none: as in Settings) and
`keep_failed: true`. A run counts for the start blocks that started it (its Started by), and
a re-run of a block (`only X`, `from X`) for the start blocks whose lines hold that block; it
is deleted only when every one of them lets it go. Runs of a flow without start blocks, and a
re-run of a block on no line, are kept for `keep_runs_for`; it never deletes a run that a
start block keeps. Each flow file's start blocks count apart, so two flows' start blocks of the
same name never delete each other's runs. Each run records the Keep runs of its flow's start
blocks, and the flow's newest run decides for all their runs: a change applies to earlier runs
too, from when the flow's next run ends (lowering The last N then deletes the older ones). The
last N counts the finished runs: a run still going is neither deleted nor counted.

### Credentials: cards and their keys

A password, token or key that a flow needs is a row of a **card**: a card has a name, e.g.
`UAT`, and rows of a key and its value, e.g. `host`, `username` and `password`. A flow names a
row as CARD.key: `secret:UAT.password` as a whole setting (a connection's password, a header's
value), `{{secret:UAT.password}}` inside a text that takes placeholders, and
`secret("UAT.password")` in Python Code. Names are letters, digits, `_` and `-`; upper and lower
case make no other name. `credentials.yaml` in the Taskloom folder lists the cards and their
keys, never a value: the values are in the system's credential store (Windows Credential
Manager, macOS Keychain). A server keeps its cards in one encrypted file instead (below).

Store a value with `taskloom secret set UAT.password`: it asks for the value without showing
it (`--stdin` reads it from standard input instead), never takes it on the command line, and
adds the card and the key if they are new. `taskloom secret list` shows the cards and keys,
never a value; `taskloom secret delete UAT.password` removes a row and `taskloom secret delete
UAT` a whole card, from the credential store too. Validate names each card or key that a flow
names (also in a connection its blocks use) and that does not exist, with its block and setting.
A run checks every card, key and value it needs before its first block, and stops naming each
one missing.

A value shows as `***` wherever Taskloom shows or keeps what a run did: the Log and run history,
the results, Data preview and the hovers, the terminal, emails and the scheduler's notices, also
when a block's code, a library or a program it starts prints it, a value of several lines too, and
as HTML holds it (`a&b<c` is `a&amp;b&lt;c` in a page). The next block still gets the value itself.
Programs on a server can see the command it runs while it runs, so Validate warns about a
`{{secret:…}}` in the `command` of SSH Command or Start Remote Process and in every other setting
put onto the server's command line (Start Remote Process's `workdir`, `log_file`, `pid_file` and
`check_after`, the `pid_file` of Stop Remote Process and Health Check, Remote Extract's `archive`
and `destination`); the Log shows `***` there too.

The editor's **Tools → Credentials…** does the same in a window. The cards are on the left, with
**Add…**, **Rename…** and **Delete**; the chosen card's rows are on the right, a key and its
value each, and always one empty row last: type a key there to add a row. Every value shows as
the same dots, whatever its length, also while you type it; a row's eye shows that value alone
until you press it again, and the window opens again with dots. Click a value behind dots to
type a new one: its box is empty then and says *has a value: typing replaces it*, and left
empty it keeps the value it has. To empty a value on purpose, open its eye and delete it all. A
value shorter than 4 characters, or empty, has a note on its row: a run cannot hide so short a
value in the Log. A key listed with no value in the credential store says *no value stored*.

- **Takes its values from**: a card can take the rows it does not have from another card, e.g.
  `DEFAULT` from `UAT`. Those rows show greyed, "from UAT"; a row of the card's own with the
  same key wins. Switch `DEFAULT` to `PROD` and every flow that names `DEFAULT.password` gets
  PROD's value at its next run, unchanged.
- **Point at another row…** (right-click a row's key) makes a row hold no value of its own but
  give another card's row, e.g. `archive_password → PROD.password`; **Delete row** removes it.
- A choice that would make a circle (two cards taking from each other, or rows pointing at each
  other), deleting a card or row that another uses, and a name with a dot or a space, or one
  that differs from another only in upper and lower case, are refused, saying why. Renaming a
  card or a key that open flows use names them and their blocks, and asks whether to rename
  only or also rewrite those flows (one change each, which Undo takes back); flows that are not
  open keep the old name, and Validate names it.
- **Save** stores every change at once, the values and the list, or none if one cannot be
  stored, and says why; **Cancel** stores nothing.

**Cards on a server.** A server has no credential store: its cards are in one encrypted file,
`cards.sealed` in its Taskloom folder, sent from the PC. In Tools → Credentials, save your
changes, then press **Send to server…**, choose the server (an SSH connection) and tick the cards
to send; a card a ticked one takes its values from, or one of its rows points at, is sent too.
The first send chooses the key of the server's file, typed twice; the PC keeps it, so later sends
ask for it only when the PC has none or it is wrong. A card the server has is replaced whole,
and its other cards are left alone. A server's scheduler starts locked: runs that need a secret
wait until your PC's scheduler gives it the key (list the server in the `keeper` setting), or
until a send gives it; a flow started by hand there asks for the key. **Change key…**
seals the file again with a new key; **Start over…**, when the key is lost, replaces the server's
cards with the ones you tick, under a new key. While the server's scheduler runs, the key and
the card values are in its memory. Anyone with admin rights on the server, or signed in there as
your user, can read that memory, or can replace the Taskloom program there to catch the key the
next time the PC unlocks it. The encrypted file protects the values on disk, in backups and from
other users, not from those people. A `secrets.yaml` or `credentials.yaml` left on a server by
an older Taskloom is not read: send its cards from the PC, then delete both files (the server's
`scheduler.log` and a flow started by hand there say they are there).

**Secrets stored before version 0.42.0** are not read any more. Enter each again as a card's
row, e.g. `taskloom secret set WAREHOUSE.password` (or in Tools → Credentials), and write the
new CARD.key where your flows and `connections.yaml` named the old secret. Then remove the old
entries, which nothing reads now:

- On Windows: open Credential Manager (Control Panel → Credential Manager → Windows
  Credentials) and, under Generic Credentials, remove the entries named `taskloom` and
  `NAME@taskloom` (NAME is an old secret's name, e.g. `warehouse_password@taskloom`).
- On macOS: open Keychain Access and delete the items named `taskloom` (their Account is an
  old secret's name), or in Terminal run `security delete-generic-password -s taskloom` until
  it finds none.
- On a server: delete `secrets.yaml` and `credentials.yaml` in the Taskloom folder once its
  cards are sent from the PC (see Cards on a server).

## Writing a block

```python
# ~/.taskloom/blocks/greet.py
from taskloom import Block, fields, ports

class Greet(Block):
    type_id = "my.greet"
    title = "Greet"
    description = "Says hello to whoever you name."  # shown when hovering over the block
    inputs = {"name": ports.Any()}
    outputs = {"text": ports.Any()}
    config = {"greeting": fields.Text(default="Hello")}

    def run(self, ctx, name):
        ctx.log(f"greeting {name}")
        return {"text": f"{self.config.greeting}, {name}!"}
```

Give each setting `help=` (what it is for) and `examples=` (1 to 3 values, each as you would
type it in Properties): its card and its entry in Help → Documentation show them, e.g.
`fields.Text(default="Hello", help="The word before the name", examples=["Hello", "Good morning"])`.

A block whose `run()` may succeed without returning all its outputs (as If gives `true` or
`false`) sets `has_done = True`: it then also has a **done** output, which fires whenever it
succeeds, for another block to run after it. A block without outputs has **done** anyway.
Without it, an output that `run()` does not return skips a block waiting for it in its run
after ("nothing reached its run-after").

## Development

```
uv sync
uv run pytest
```

The JDBC tests start an H2 database server and need Java; they download the H2 jar once.
GitHub Actions (`.github/workflows/build.yml`) runs the tests on Linux and Windows, builds
the Windows zip and the Linux runner, and smoke-tests both; tagging `v*` publishes them.
It runs for a `v*` tag, a pull request, or by hand (Actions > test and build > Run workflow:
`tests` runs only some tests, `features` only some features' mutation testing, for example
`updates, braces`, and keeps a result that passes); a push to `main` starts nothing. Tests,
and a long mutation testing (`parts:` in its mutants yaml), are split over several machines at
once. A model check or mutation testing is taken from the newest earlier run whose files it read
were the same, unless that run is over 30 days old or `fresh` is set; the proof PDF names it.

The documentation website, <https://lben.github.io/taskloom/>, has the pages of Help > Documentation
with the built-in blocks; `uv run python packaging/docs_site.py site` builds it into `site`. After
the release of each `v*` tag, the workflow's `pages` job publishes it on GitHub Pages. Nothing waits
for that job, so it never holds up a release. It needs a one-time switch: in the repository's
Settings > Pages, set Source to GitHub Actions (until then the job fails on its own). If GitHub
then refuses to deploy from a tag, also add the tag rule `v*` once under Settings > Environments >
github-pages > Deployment branches and tags.

## License

MIT. The packaged editor includes dulwich (Apache-2.0 or GPL-2.0-or-later), urllib3 (MIT), and
mmdr and novasvg (MIT), which draw Mermaid diagrams; their licence texts are in its `licenses`
folder. mmdr is built from Rust components, some under the MPL-2.0 or the EPL-2.0 and included
unmodified: `licenses/mmdr` has those licence texts, where each one's source is, and mmdr's
full list of components. Most of the blocks' icons are from Tabler Icons (MIT); its licence text
is next to them, in `taskloom/editor/icons`, and in the packaged editor's `licenses` folder.
