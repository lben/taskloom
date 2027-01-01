# Release notes

## 0.49.0

Everyday editing: Undo in every text field, a canvas that opens where you left it, HTML shown as a
page, and what came into a block and went out of it in each run. Save as… now opens the copy in a
tab of its own.

Undo while you type. **Ctrl+Z** in a text field (Cmd+Z on macOS) takes back what you typed in it,
step by step, and **Ctrl+Y** or **Ctrl+Shift+Z** brings it back, in every field of every block,
flow and window. Each field keeps its own steps until you close Taskloom: also after you go to
another field, block or tab, and after you close the flow or the window and open it again. Letters
typed one after another are one step; a paste, and what a button or a list writes in the field,
is a step of its own. On the canvas the same keys undo and redo changes of the flow, where all you
typed in one visit to a field is one step. What you type in a password's field is forgotten once
you leave it. A field keeps up to 1,000 steps, and all fields together 32 MB: the oldest go first.

The canvas. Each flow opens with the zoom and at the place you left it, also after Taskloom is
restarted or updated (for the 200 flows you closed last, on this computer). A flow you never
opened, or whose place shows nothing of it now, opens showing the whole flow. **Fit**, beside the
zoom, shows the whole flow at any time. With the hand left of the zoom pressed, dragging with the
left button moves the canvas and changes nothing in the flow; click the hand again to select and
move blocks. It is off when a flow opens, and the middle button moves the canvas either way.
Right-click in the empty middle of a Loop for the Loop's menu, with **Add text here** and
**Paste** at its end.

A value typed on an input. Its box stays beside the input while you zoom, or move the canvas or
the block, and hides while the input is out of view. Esc, wherever the keyboard is in the window,
or a click on the canvas closes it and drops what you did not keep with Enter.

HTML in Data preview. What HTML Template and Table Stylizer give, and any other text that begins
with an HTML tag, shows as a page, on white as in an email. **Source**, at the right of its name,
shows its code, and **Page** goes back. A page over 200 KB, or one slow to draw (very many table
cells, or tables inside tables), opens as Source and says why: Page still draws it, which can take
several seconds, for a slow one even minutes, in which Taskloom does not answer. Ordinary emails
open as pages. Showing a page
fetches nothing from the internet, opens no file, runs no script and follows no link: a grey box
stands where a picture or a chart would be (the email has them). An email program or a browser can
place things a little differently.

Run history. With a block selected, each run has the columns **Inputs** and **Outputs**, with a
line for each hole: a table's size (`rows: table, 1,204 rows × 8 columns`), or the first 60
characters of any other value. A dash says that nothing came in or went out, and a password shows
as `***`. A block in a Loop shows its last item to end and says so, e.g. `(last of 12 items)`. A
run from before 0.49.0 says `not kept` for its inputs. Click a run to see in Data preview what the
block gave in it, marked with the run; **Back to the latest**, or a new run, ends that.

Save as…. File → **Save as…** writes the copy, opens it in a tab of its own and shows it. The
original's tab keeps its file, its unsaved changes (the copy has them too), its undo steps, its
results and a run still going. The copy does not run by itself: **Active** is unticked in its
Schedule blocks, a `triggers:` list in the file is left out, and the status bar says so. Tick
Active and save to schedule it. A new flow that has no file yet gets its first one in the same
tab. A file open in another tab is never saved over: choose another file, or close that tab first.

Amend. File → **Save & Commit…** has the box **Amend the last commit**, to correct its message or
add what you forgot. Ticked, that commit's message comes into Message to edit, and the window names
the commit and what changes in it; unticked, what you had typed comes back. Its author, its other
files and what you staged in Git stay as they are; a signed commit loses its signature. The box is
grey, with the reason, when there is no commit yet, or when the last one is already in a remote
branch this computer knows of.

Arrows and Boxes. The blocks tree's group **Annotations** has **Arrow** and **Box** beside
**Text**: drag one onto the canvas, or double-click it. They never run, take no line and change
nothing in what the flow does. A Box lies behind the blocks and you grab it by its frame: a click
inside it reaches what is there, and moving it moves what lies wholly inside. Properties has the
arrow's heads, and the colour, the thickness and **Dashed** of both. The flow file keeps them.

Runs you did not start here. A flow's tab shows a turning circle while the flow runs, whoever
started it: you, the scheduler service, a terminal or another window.

What code prints is in the Log and in Run history as it is printed, also from your own Python
environment. It stays there when the run is stopped or killed; only a power cut may lose the last
lines.

Running again. When **Run only this block** is refused because nothing reached an input, the
message now names the block to run from, or says to run the whole flow. When some items of a Loop
keep results made with what a block gave before it ran again, the question with **Carry on** says
how many; carried on, the Loop and what follows it stay marked **old ·**.

Scheduled flows. While the drive of a scheduled flow that is not open in a tab does not answer,
the editor and the other scheduled flows go on; the flow shows as cannot be read now, and you are
told once after 30 seconds. A flow whose path no file can have is listed with the reason.

Flow files written by hand. Parameters written wrongly are named with their line and how to write
them, on the Parameters tab and by Validate, and stay in the file as written. The Table Stylizer's
form opens whatever number the file holds: a box that cannot show it says what the file has, e.g.
`true: not 0 to 50`, and the file keeps it until you type another.

Different from 0.48.0:

- After Save as… you have two tabs, with the copy in front. Before, the tab went on as the copy,
  and a copy with a Schedule was scheduled at once.
- A flow opens where you left it, no longer always whole.
- HTML opens as a page, no longer as text; a large or slow one still opens as Source.
- A click on a run in Run history, with a block selected, changes what Data preview shows.
- A click on the canvas closes an input's box and drops what you typed: press Enter to keep it.
- The empty middle of a Loop has the Loop's menu, no longer the canvas's.
- The blocks tree's group Notes is now Annotations.
- Run only this block on a Loop whose items all finished runs every item again. Before, it ran
  none.

Fixed, each in 0.48.0 too, and since the version named where there is one:

- Secrets. A password with `&`, `<`, `>`, a quote or a line break, put into a page by HTML
  Template, could be read in Data preview, the Log and Run history. So could, in the Log, one that
  code printed and that ended in spaces or a line end or began with an empty line, and a part of a
  very long one when code failed.
- What you had just typed in Parameters or Flow settings was lost if you changed tab, closed, saved
  or pressed F5 before leaving the field.
- Save as… onto a file open in another tab wrote over it without a word (since 0.5.0), and after
  Save as… a crash brought back only the copy (since 0.7.0).
- Parameters written wrongly by hand were lost at the next save.
- In Credentials, a letter typed in a stored value's box and taken back emptied the value.
- Code in your own Python environment: what it printed came late and was partly lost at a stop,
  and `os._exit(0)` failed with a file not found.
- On Windows, many lines printed at once took up to a minute to reach Run history.
- A line that was only a number, e.g. `100`, could take the lines read with it out of the Log.
- While a scheduled flow's drive did not answer, the window froze, the first start after an update
  hung, and the scheduler service could not be turned off.
- One scheduled flow with a path no file can have kept all the others from starting, and kept the
  older versions of Taskloom on the disk.
- Running from a block that feeds only the blocks behind a Merger set to each line as it finishes
  ran them once with all lines together, not once for each line, and showed it as a success.
- Carrying on a Loop connected to another list since went on with what the earlier item in that
  place had made, and showed it as a success.
- A Loop or a Merger inside a Session, run again, sent its requests without the Session's cookies.
- With the disk full, a run hung until you pressed Stop, and running from there could send again
  what had been sent, without asking.
- The box of an input's value stayed behind when the canvas or its block moved, and Esc did not
  always close it (since 0.41.0); Enter kept nothing after you chose a type; in a small canvas the
  zoom covered it.
- A text on the canvas whose place was written as `.inf` froze the editor (since 0.13.0).
- Blocks without a place lay on each other after Restore in Commit History, after Check flows fixed
  an open flow, or after a crash.
- In the dark theme, what is selected on the canvas and what is said in red could hardly be seen
  (since 0.28.0).
- The right-click menu of a field you had just typed in, and the calendar of a date, closed as they
  opened.
- Behind an emoji in a code box, the colours were one letter off, and Enter and Tab indented
  wrongly (since 0.24.0).
- A long block name kept the window wide.
- In Settings, the heading **Taskloom command on the server** was cut.
- Table Stylizer: the form did not open when a number in the file was too large for its box; **Back
  to Taskloom's own look** did nothing on a colour scale's colours; a padding of `true` showed as
  0 px; changing one rule took `true` out of the others; a font, a currency's sign or a totals
  row's text that is not in the list was dropped unless you pressed Enter; a Font box you only went
  through wrote a font; and the window of **Other colour…** closed by itself when a run or an
  import ended meanwhile.
- Validate stopped with a Python error at a number of hundreds of digits in a Table Stylizer, and
  named some values as Python writes them (`True`, `None`), not as the file has them.
- A block with an empty `config:` in a flow file written by hand could not be set in Properties.
- `git reflog` left out the commits Taskloom made (since 0.24.0).

## 0.48.0

Fixes only: what you reported, and panels that show only where you are.

Connection lists. A block's connection setting is named by the type it needs (**API Connection**,
**Database Connection**, **Server Connection**, **Email Connection**) and lists only the
connections of that type. With none of them it says so, e.g.
`(no Web API connection type configured yet)`, and never that there are no connections when there
are some. A connection of another type that the block already names shows with its type, not as
missing; one that is in no list shows as missing. When `connections.yaml` cannot be read, the
list says so, names the wrong entry and shows how to write it, instead of looking empty; **Send
them with** in Tools → Settings is the same list and says the same (a name can no longer be typed
there). This holds for every block with a connection, for **Path on** (which always offers This
computer) and for blocks of your own. **New…** in Tools → Connections asks for the type first,
and **New…** beside a block's list opens on the type that block needs, the block staying
selected.

The Log. With a block selected, the Log shows only that block's lines, of every kind and for
every type of block; a problem found before a run is under the block it is about. A run's start
and end lines and the warnings about the whole flow show under **All blocks** only. Every line
starts with its date and time, and each warning shows once per run. The Log opens on the **Latest
run**: the runs going now, or else the one that ended last; **Earlier runs too** (top right) adds
the flow's earlier runs above it, as far back as Run history keeps them. Opening a flow shows its
latest run in the Log, and its canvas without the marks of an earlier run (ticks, crosses, times,
outputs) until you run it or open a run. Right-click → **Clear log** empties what the Log shows
for this flow until you open the flow again: it deletes nothing from Run history, and lines
written after it still come. A run you did not start here (started by the scheduler service, a
terminal or another window) comes into the Log of its open flow while it goes, each line within 3
seconds of being written, once and in order, and the canvas shows its blocks as for a run started
with Run now; it never changes which tab is in front. Only the text that a library or a database
driver prints by itself is not there, as Taskloom keeps it nowhere.

Panels show where you are. Data preview shows only an output of the block selected in the flow
you look at: nothing with no block or several selected, after a click on the empty canvas or
after you change tab. As a new run starts, the output of the run before leaves it, and with the
last flow closed every panel is empty. With a block selected, **Run history** lists only the runs
that block took part in: Run, Started, Started by, and the block's own **Status**, **Duration**,
**Tries** and **Error**; with none selected (or **Show all**), the flow's runs. No panel shows a
line, an output or a run of another flow or block.

New blocks are new. A block you put on the canvas, or paste, shows no output, no status, no Log
lines and no runs, whatever name it gets, also after a save, after closing and opening the flow
and after a restart. A block you rename keeps its results, its Log lines and its runs (a Schedule
block also its count and its waiting runs), and the blocks after it run again with the same
inputs. A deleted block that Undo brings back has its results again. For this, a block you add,
paste or rename gets an `id` line in the flow file (see below).

The running flows bar. Bottom left, the bar counts the flows of this computer, e.g.
`2 running · 5 scheduled`; hover it (or click it) for the list. First every flow running now,
however it was started, with since when and an icon for how: a play sign for the editor, a clock
for a schedule, `>_` for a terminal (a run started before 0.48.0 has none). Then, in grey, every
flow that waits for its scheduled time, with the clock and its next time, the scheduled runs that
wait for their turn, and the flows that cannot run because their file is gone, cannot be read now
or has a mistake; with the scheduler off or paused, a row says so instead of a time. A flow
scheduled on a server is not in the list, and the bar's tooltip says so. A run that starts or
ends, and a flow scheduled or taken off, shows within 3 seconds, without a click.

Table Stylizer. Every colour offered by name is that colour: Red is red. The soft fills say so in
their names: Light red, Light amber and Light green, and in a colour scale Soft red, Soft yellow
and Soft green. A flow keeps its colours as codes, so none changes: a colour chosen as "Red"
before stays that pale pink, now named Light red. **More…** of a column opens its options right
under the list of columns. A column kept on one line is on one line in the email as Outlook draws
it, its header too, also when its **Width** is less than its text: the column then grows. Table
settings has **Space between cells**, 0 to 20 px: 0 (the default) is a grid whose cells share
their lines, as before; with more, the cells stand that far apart, written so that classic
Outlook draws it. With the pattern grid each cell has its own border, with lines between rows a
line under each row that breaks where the cells are apart, with outside only one unbroken line
around the table, with none no lines. The sample shows it, and stripes, rules, sizes and position
keep their meaning. When the padding of a table's sides differs, Table settings reads `mixed` and
shows each side's value. **Import look from file…** takes the space between a reference's cells
(set by `cellspacing`, by `border-spacing` or by borders that are not collapsed) and names it
under Taken; an `.html` page or an email that says nothing about it gives the 2 px a browser
draws. It lists under Not taken every value it does not take, each with the reason that is true
of it. What a reference says now wins over the Table look in Settings: no borders, no padding or
no fill stays none, and text it gives no colour under a fill it names is black, as a browser
draws it. One line and Space between cells were checked in the email's HTML (the `nowrap` and
`cellspacing` that classic Outlook reads), not in Outlook itself: look at such an email in
Outlook once you have updated.

A program that cannot be started (its file is gone, may not be run, or is blocked, e.g. by an
antivirus program) no longer keeps the editor waiting: the run ends at once as failed, however
you started it, nothing shows it as running, and Run history does not list it. The Log says so in
one line under All blocks: the program's full path, what the system said and what to do. Once the
program is there again, the next run works in the same open editor. **Save and test connection**
and the **Python environment** window say the same line where their result shows.

The proof. A release's proof PDF tells what is new against the last version that was released,
never against a tag whose run failed. The proofs of 0.29.1, 0.40.1, 0.42.1, 0.46.1 and 0.47.1
said that nothing was new: each was compared with the version just before it, whose tag's run had
failed, so that it was never released, and which already had the changes (so since 0.25.0, where
the proof first told what is new). A catch-up PDF names, for each of those five, what was new in
it, with the pages that show it copied from that release's PDF, their text still searchable; no
test ran again for it. It is one more file of this release and of each of those five; nothing
published is replaced.

Fixed, each since the version named:

- Connections. A block's list said `(no connections yet: click New…)` although connections were
  registered, as it showed only those of the type the block needs, and a connection the block
  names whose type was changed in Tools → Connections showed as `(missing)` (since 0.6.0). One
  wrong entry in `connections.yaml` made every list look empty and **Send them with** in Settings
  an empty list; a file that could not be opened left Properties half built, and neither Tools →
  Connections nor Settings opened (since 0.5.0). A long connection name made Properties wider and
  pushed **New…** out of sight (since 0.5.0), and so did an API Request's note under its list
  (since 0.35.0). An API Request whose connection is of another type, or whose URL is no web
  address, now shows how to write it right (since 0.35.0).
- The Log. With a block selected it still showed the warnings about other blocks and every run's
  first and last lines (since 0.21.0). A line showed the time without the date, so a run of last
  week looked like one of today (since 0.5.0). Each warning came twice after Run now (since
  0.5.0). A renamed block's earlier lines showed under All blocks only (since 0.5.0). A run that
  the scheduler service or a terminal started came into the Log only when it had ended, all at
  once (since 0.10.2). The first line of a run opened from Run history lacked its parameters
  (since 0.13.0). A table made just after the clocks went back, as when summer time ends, showed
  before lines the run had said earlier (since 0.21.0).
- Panels and blocks. Data preview went on showing an output of another flow, or of the block
  selected before, after you changed tab or selected nothing (since 0.5.0). Run history listed
  the flow's runs whichever block was selected (since 0.5.0). A new block came with the output,
  the status and the runs of a deleted block that had had its name (since 0.5.0). After a block
  was renamed, a later block could not be run again with the same inputs (since 0.10.0).
- The bar. With flows scheduled and none running it said "No flows running", and nothing showed
  that they were scheduled (since 0.16.0). On Windows, a run whose process this user may not look
  into, such as one of another account, was marked as crashed while it still went (since 0.16.0).
- Programs that cannot be started. Such a run never ended: its flow showed as running for up to 2
  seconds more, then as if you had not run it, and nothing said why (since 0.5.0). Save and test
  connection said Testing… for ever (since 0.6.0). The Python environment window kept its buttons
  greyed out and said nothing (since 0.7.0), and did not open at all with an environment whose
  Python may not be run (since 0.10.0).
- Table Stylizer (since 0.46.1). Red in every list of colours was a pale pink, and Green and
  Amber as pale. More… of a column opened under the style bar, out of sight. A column kept on one
  line could still break in Outlook at a hyphen, its header too, when its Width was less than its
  text. Table settings showed the left padding as every side's.
- Import look from file (since 0.47.1). A reference whose cells stand apart was imported with its
  cells touching. One with `border="0"` or `border: none` got the lines of the Table look in
  Settings or Taskloom's own, and nothing said so where a reference says nothing of its borders
  or padding. Lines all round a reference's cells were listed under Taken but not all drawn where
  the Table look in Settings sets other borders, and a fill or stripes said to be none kept the
  fill of Settings, or Taskloom's own, without a word. A filled header row whose text has no
  colour kept the white text of Taskloom's own header row, where a browser draws it black. A
  table's `align` beside a margin of its own lost a line under Not taken, or was taken as
  centred. Sizes worked out from a font size the import cannot read, sizes in `rem`, and
  `inherit`, `initial`, `unset`, `revert` or `revert-layer` on a font, text, padding or border
  were written otherwise than a browser draws them, and so was a header's bold under a weight of
  normal; a table's `border` attribute such as `00` or `-1`, a border width between whole pixels
  (1.5px written 2 px, where a browser draws 1), a `<font face>` naming a keyword, a font name in
  quotes spelt as a keyword or a generic font, and a border width a browser ignores were read
  otherwise too. Now each is imported as a browser draws it, or listed under Not taken with why.
- HTML Template. In a Template, `<!-->` and `<!--->` end a note at once and `--!>` ends a note,
  as in a browser; before, the text and any `{{name}}` up to the next `-->` were left out of the
  email, without a word (since 0.27.0).

### Flow files saved before this version

They have no `id` lines and need none: a block without one goes by its name, so the flow opens,
runs and saves as it is, and its earlier runs still match its blocks. From this version on, a
block you add, paste or rename gets an `id` line in the flow file (a renamed one: the name it
had, e.g. `id: load_sales`), which Git shows as one more line. Taskloom tells blocks apart by it;
no message and no `{{name}}` shows it. **Save as…** takes the ids into the copy, and the runs
stay with the file they ran from.

### Runs kept from before this version

In the Log (with **Earlier runs too**, or a run opened from Run history), a run recorded before
0.48.0 has the line that names a block's tables right under its first line, before everything its
blocks said. A run from 0.48.0 on has it where the block made it.

### Tables imported before this version

**Import look from file…** now writes what the reference says also where the Table look in
Settings sets something else: `borders: grid` (the whole table's) for lines all round the cells,
`fill: none` for cells or stripes said to have no fill, and `color: "#000000"` for text the
reference gives no colour under a fill it names. A Table Stylizer imported before 0.48.0 has none
of these lines, so its table keeps there the lines, the fill or the text colour of the Table look
in Settings, or of Taskloom's own look. To take the reference's, import the same file again: it
replaces the look of the whole table, the header row, the body and the stripes, and keeps the
columns and the rules.

### HTML Templates saved before this version

A Template whose text was left out after a note ended by `<!-->`, `<!--->` or `--!>` now shows
that text, and Validate reads it: if it holds a `{{name}}` that is no input or flow parameter, or
a `{{` never closed, Validate, and a run of that block, now stop on it where they passed before.
Correct the name, or put that text inside a note that ends with `-->`.

## 0.47.1

Released on 2026-12-17: the Table Stylizer's import, totals rows and colour scales, and one Table
look for every table. 0.47.0 was not published (in its last check, a test of the scheduler ran out
of time on Windows); 0.47.1 differs from it only in that test, and has all of it.

Import look from file… At the top of the Table Stylizer's Table settings, it takes the look of a
table once from a `.css`, an `.html` (with its own `<style>` and a `.css` its `<link>` names in its
folder), an `.eml` or an Outlook `.msg`. It sets the whole table, the header row, the body and the
stripes, and leaves the columns and the rules as they are. A file with several tables asks **Which
table?**. Under **Not taken** it lists what it left out, each with why; a file with nothing usable
changes nothing, and it says so. It fetches nothing from the web and reads no file outside the
picked file's folder. The editor keeps working while it reads, and one Undo takes the import back.

Totals rows. **Add a totals row** puts a row under the table's body, with a metric, a text you type
or nothing under each column: Sum, Average, Median, Percentile… and more for numbers, Earliest and
Latest for dates, counts for any column. A metric is worked out from the values as the cells show
them and covers every row of the table, also with **Only the first** N rows (the note under the
table then says so).

Colour scales. On a number column, a rule can be a **Colour scale** of 2 or 3 colours: each cell is
filled with a colour blended by its number, as Excel's colour scales do, between the column's
lowest and highest numbers or numbers you type.

Table look. Tools → Settings → **Table look** → **Edit…** sets the look of every table Taskloom
writes on this computer: those of Send Email and HTML Template, of the run notices, and whatever a
Table Stylizer leaves unset. You style a made-up table, or import a look from a file; until you set
one, tables look as before. It is kept in `table-look.yaml` in the Taskloom folder: a value
Taskloom refuses there fails Validate for a flow that may write a table, naming the setting and the
file. **Send to server…** in the same window copies the look to the servers you tick, and says
which have a Taskloom too old for it. The guide's "Table Stylizer: a table styled for email" and
"Table look: one look for every table" tell it all.

Fixed: since 0.43.0, **Send to server…** in Tools → Credentials could say `Socket is closed` when
Taskloom on the server refused the command at once, as a version too old for it does. Now it says
what the server answered.

## 0.46.1

Released on 2026-12-12: a new block, the **Table Stylizer** (under Reports), styles a table for an
email without code. 0.46.0 was not published (in its last check, on Windows, one of the editor's
Yes/No boxes took longer to show than the check allows); 0.46.1 differs from it only in that check,
which now times a slow box a second time, and has all of it.

The block takes one table and gives it as HTML, which Send Email and HTML Template show as a table.
Properties shows a sample: the first 50 rows of the table from the block before, styled as the
email shows them, changing as soon as you change a setting. Click a cell or a header to select its
column (Ctrl or Shift for more) and style it from the bar beside it; the bar's **Scope** widens the
selection to the header row, the body, the stripes or the whole table, and **More…** opens every
other setting. Each change is one step of Undo.

The look. Font, size, colours, bold, italic, underline, upper or lower case, alignment, padding,
borders and widths, for the whole table, the header row, the body or a column, and the fill of the
stripes. Where two settings meet, the narrower one wins; what you leave unset keeps Taskloom's own
look. Each column also has its header text, a **Show** tick, its place in the order and its number
format: number, currency, percent, date, or a format of your own written as in Python, with
Excel's quick buttons for $, %, thousands and decimals.

Rules colour the cells of one or more columns, or the whole row, when a condition holds: Above,
Below, Between, Equal to, Is empty, Is one of… picked from a list and said as a sentence, or a line
you write as in Check Table. A rule tests the number the cell shows: 79.9999 shown as 80.00 counts
as 80. The lower rule wins, and you drag rules into order.

What the email shows. Every row, unless you choose **Only the first** N rows; an empty cell stays
empty, and a table with no rows shows its header and "no rows", or a text of yours. Text always
shows as typed, so a `<b>` in a cell does nothing. A setting or a rule naming a column the table
does not have fails the run, naming it. The styles were checked against published tables of what
Outlook shows, not in Outlook itself: the guide's "Table Stylizer: a table styled for email" has a
test flow to send yourself.

Fixed: since 0.5.0, the error line in Properties read its text as HTML, so a `<b>x</b>` in it
showed as a bold x. Now it shows as written.

## 0.45.0

How far a failed try got. A block that may change something outside now says how far its failed
try got, in its `error` output's `outcome`: *nothing done*, *part done* (the files it did) or
*may have happened* (what and when, e.g. the email "Sales" to ana@example.com may already have
been sent at 09:02). A try that did nothing is tried again, one that did part of its work is
tried again for the rest only, and one that may have happened is never tried again by itself,
neither by its own Retry nor after the others. With its `error` output going to no block, such a
block ends **needs you**: purple on the canvas with what and when, said once in the Log, needs
you in Run history, and the run fails (the scheduler counts it as failed). A Loop
counts an item that needs you with `!`, and a Loop, Splitter or Merger that goes on with the
others lists it on its error output. When doing the work twice does no harm, tick **Safe to
repeat** in the block's Retry and timeout box: Send Email, SSH Command, Start and Stop Remote
Process, a Run Query that writes, and an API Request once POST, PUT, PATCH or DELETE is chosen.
So an SSH Command or Start Remote Process that fails after its command or start script went, and
a Run Query that writes and fails after its statement was sent, now end needs you instead of
failed, unless their `error` output is connected.

Running again by hand: Run only this block, Run from this block on, and Carry on or Run all
again on a Loop ask one question first when they would do again what may already have happened,
naming each with what and when. **Yes** does it again, **No** leaves it needing you and runs the
rest, **Cancel** (the default) runs nothing. `taskloom run` refuses such a run before anything
runs, saying what and when: add `--repeat` or `--no-repeat`. A scheduled run never asks. Copy,
Move and Delete Files note each file as soon as it is done, so carrying on after a crash does only
the rest; run anew from a block before it, Copy Files does all its files again and, with
Overwrite off, replaces only the files its own earlier try put there.

API Request: without a Timeout it now gives up on a server that sends nothing for 60 s (`no
answer from api.example.com:443 within 60 s`), never on one that keeps sending. When a server
answers 429 or 503 (to GET, HEAD and OPTIONS, any status from 500 to 599) with a Retry-After, the
block's own Retry waits what it asks, up to an hour, and a Loop that tries it again after the
others waits it too, never past its Give up after; the Log says long waits in seconds (`waiting
3600 s`). A POST, PUT, PATCH or DELETE answered with another status from 500 to 599 may have been
carried out: it needs you. Run now (and `taskloom check --fix`) on a flow without start blocks
whose first blocks are inside a Session connects the Manual Start it adds to those blocks, no
longer to the Session's box, which made the run refused. Copy and Move Files of a folder on
Linux, macOS or a server keep a backslash in a file's name (`a\b.txt`), no longer putting the
file in a new folder `a`. A Merger set to each line as it finishes lists its failed runs on its
error output in line order, no longer in the order they finished, and Run from this block on, on
a Loop whose items hold a password (also inside a pair or a set, or as a dict's key), asks whether
to carry on, as on any other Loop. Run from this block on, from a block that gives to a block inside a Loop, runs the Loop again
and what comes after it, no longer leaving the block inside with its old outputs. The guide's
"Retry" under Flows tells it all.

## 0.44.0

If one fails. A Loop, a Splitter and a Merger set to each line as it finishes now have an
**If one fails** setting. *Stop* (as before): after a failure no new item starts, and the items
that never started show as not run. *Go on with the others*: a failed item never stops or delays
another; the results of the items that worked go out on the normal output, and the failed items
with their errors on the error output, so the flow can use the good part and report the bad
part. *Try it again after the others*: as go on, then the failed items are tried again in
rounds, in their order, each from the block that failed, reusing what already worked: 3 tries,
a wait of 1 minute, and no new try 1 hour after the first round, unless changed; Properties
states the worst case. Every try is one line in the Log and in Run history, and Stop ends any
wait within 2 seconds; what it ended shows as stopped, not failed.

An error that can never work is not tried again, by the block's own Retry or after the others,
and the Log says why: a query the database refuses as wrong, a wrong password or a locked
account, an HTTP answer from 400 to 499 other than 408 and 429, a missing setting. An error in
your own Python code is tried again only when its block's Retry is on. A block that may change
something outside (Send Email, SSH Command, Start and Stop Remote Process, an API Request that
sends POST, PUT, PATCH or DELETE, a Run Query that writes) is tried again only when it failed
before it sent anything.

Run Query: Stop or its Timeout (none unless set) cancels the query at the database, and a new try
never starts while the old query may still be running. Each database connection has a **Login
time limit** in Connections… (30 seconds unless changed), and the error says which limit was
reached. **Run from this block on** on a Loop whose run ended early asks whether to carry on with
the items that did not finish or to run them all again. A Merger offers no Retry and no Timeout
any more: it does no work of its own; Validate says so when a flow file sets them. The guide's
"If one fails" tells it all.

## 0.43.0

Credentials on a server. A server's cards are kept in one encrypted file, `cards.sealed` in its
Taskloom folder, sent from the PC: in Tools → Credentials, save your changes, then press
**Send to server…**, choose the server (an SSH connection) and tick the cards to send; a card
they take values from, or one their rows point at, is sent too. The first send chooses the
file's key, typed twice, and the PC keeps it in its credential store. The key is never written
on the server: the PC gives it to the server's scheduler, which keeps it in memory only, and a
run it starts gets its values through a pipe. Until then the server's scheduler is locked: a run
that needs a secret waits ("waiting: locked" in its `scheduler.log`), and at the unlock those
times count as missed times. List the server in the `keeper` setting so your PC's scheduler
unlocks it; a flow started by hand on the server asks for the key. The guide's "Cards on a
server" tells it all, with what the encrypted file does not protect against.

### Secrets on a server before this version

A `secrets.yaml` or `credentials.yaml` on a server is not read any more. Send its cards from
the PC (Tools → Credentials → Send to server…), then delete both files from the server's
Taskloom folder; until then the server's `scheduler.log` and a flow started by hand there say
they are there.

## 0.42.1

On Windows, the scheduler service no longer tells you that the list of scheduled flows cannot be
read when it reads the list just as the editor saves it: it reads the list again, as it already
did when the list was held open for an instant. 0.42.0 was not published (its last check found
this); what it brings is below, and 0.42.1 has all of it.

## 0.42.0

Credentials are cards of keys. A password, token or key that a flow needs is a row of a card,
named CARD.key (e.g. `UAT.password`): `secret:UAT.password` as a whole setting,
`{{secret:UAT.password}}` inside a text that takes placeholders, `secret("UAT.password")` in
Python Code. `credentials.yaml` in the Taskloom folder lists the cards and keys; the values are
in the system's credential store (Windows Credential Manager, macOS Keychain). Validate names a
card or key that does not exist, with its block and setting, and a run stops before its first
block naming every card, key or value it needs and does not find. A secret's value shows as
`***` everywhere Taskloom shows or keeps what a run did. The guide's section "Credentials: cards
and their keys" tells it all.

### Secrets stored before this version

They are not read any more. Enter each again as a card's row, with
`taskloom secret set WAREHOUSE.password` (it asks for the value) or in the editor's
Tools → Credentials window, and write the new CARD.key where your flows and `connections.yaml`
named the old secret. Then remove the old entries, which nothing reads now:

- On Windows: open Credential Manager (Control Panel → Credential Manager → Windows
  Credentials) and, under Generic Credentials, remove the entries named `taskloom` and
  `NAME@taskloom` (NAME is an old secret's name, e.g. `warehouse_password@taskloom`).
- On macOS: open Keychain Access and delete the items named `taskloom` (their Account is an
  old secret's name), or in Terminal run `security delete-generic-password -s taskloom` until
  it finds none.
- On Linux: delete the old secrets' lines (names without a card) from `secrets.yaml` in the
  Taskloom folder.
