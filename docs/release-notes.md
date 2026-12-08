# Release notes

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
