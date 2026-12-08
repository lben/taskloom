------------------------------ MODULE ItemRounds ------------------------------
(***************************************************************************)
(* Reliable queries and groups (docs/promises/reliable-io.yaml, RL-3,     *)
(* RL-4, RL-7, RL-8, RL-9, RL-11; docs/promises/outcomes.yaml, RL-14,     *)
(* RL-16): the items of a group (a Loop's items, a Splitter's lines, a    *)
(* Merger's each-line runs) with "If one fails" set to "try it again after *)
(* the others" (taskloom/rounds.py drives it).                             *)
(*                                                                         *)
(* Round 1 gives every item its first try, in item order, at most N at    *)
(* once.  Once a round is fully done, the next gives each item that       *)
(* failed in it another try, in item order (no overtaking), each after    *)
(* its own wait (counted from its own failure: Wait, or the server's ask  *)
(* when that is longer).  The give-up time is counted from the end of     *)
(* round 1 and limits only the tries again; an item whose server's wait   *)
(* would end after it is given up at once.  An item's try runs its blocks *)
(* in order; a block can work, fail (the try fails there, having done     *)
(* nothing or maybe its work), fail by its Timeout (its query may then    *)
(* still be running at the database), fail with an error that can never   *)
(* work (not tried again), or wait for its own Retry (the item pauses,    *)
(* then takes the next free place).  A failure of a block whose error     *)
(* output is connected (handled) lets the item go on to its next block.   *)
(* A try that may have done its work, on a block not marked safe to       *)
(* repeat and not handled, ends as "needs you": final, never tried again. *)
(* Stop may be pressed at any moment.                                     *)
(*                                                                         *)
(* The design rules are switches, so each invariant can be shown to fail   *)
(* without its rule (tests/test_item_rounds_model.py):                     *)
(*  - ResumeAtFailedBlock: a try again starts at the block that failed;   *)
(*    the blocks that worked are not run again (NoWorkedBlockAgain, RL-4);*)
(*  - TriesLimit: an item that had its tries is not tried again            *)
(*    (TriesBounded, RL-7);                                                *)
(*  - GiveUpStopsTries: no try again starts once the give-up time has     *)
(*    come (NoStartAfterGiveUp, RL-3, RL-7); with TriesLimit, the group   *)
(*    always ends (AlwaysEnds, RL-7);                                      *)
(*  - StopEndsWaits: Stop ends every wait at once; an unfinished item is  *)
(*    stopped, one never started is not run (NothingWaitsAfterStop,        *)
(*    StoppedNotFailed, RL-8);                                             *)
(*  - PausedGivesPlace: an item whose block's own Retry waits gives its   *)
(*    place to the next item and, when that wait is over, takes the next  *)
(*    free place (off: it takes its old place back at once) (AtMostN,     *)
(*    RL-9);                                                               *)
(*  - OneTryAtATime: a new try of an item starts only when it has no try  *)
(*    going (off: the round also starts one whose own Retry waits)        *)
(*    (NoItemTwice, RL-9);                                                 *)
(*  - WaitForOldQuery: no new try of an item starts while its old query  *)
(*    may still be running at the database (NoTryWhileDraining, RL-11);   *)
(*  - NoRepeatMayHave: a try that may have done its work, on a block not  *)
(*    safe to repeat and not handled, ends as "needs you" (off: it fails  *)
(*    and is tried again) (NoMayHaveAgain, RL-14);                         *)
(*  - KeepHandled: a try again, and the rest of a try, skip the blocks    *)
(*    that worked and those whose "may have happened" went to their error *)
(*    output (off: they start at the first block that did not work and    *)
(*    go on block by block) (NoMayHaveAgain, NoWorkedBlockAgain, RL-4,    *)
(*    RL-14).                                                              *)
(*                                                                         *)
(* Abstracted: time is ticks.  Wait, GiveUp and the server's ask are      *)
(* counted in ticks; waitLeft and giveUpLeft count down to 0, so only how *)
(* much is left is kept (taskloom/rounds.py compares times in seconds;    *)
(* one tick of the model is the trace's minute).  A try takes any number  *)
(* of ticks.  The group is closed from the start (all its items are       *)
(* known).  Only this mode is modelled: "stop" and "go on with the        *)
(* others" never try again.  The code gives an item whose old query may   *)
(* still be running no new try at all; the model lets it wait until the  *)
(* query is gone, which allows more behaviours.  Which blocks are handled *)
(* is chosen at the start, any of them; the blocks safe to repeat are     *)
(* none or all (then none is handled): a "may have happened" on a block   *)
(* safe to repeat acts as "nothing", so marking some adds no behaviour,   *)
(* and a block both safe and handled acts as handled.  "Part done" is not *)
(* a separate outcome: the block's next run goes on with the rest, which  *)
(* for the rounds is a try that did nothing.  A Timeout gets no answer,   *)
(* so no server's ask, and is not modelled on a handled block.  Of the    *)
(* runs of an item's blocks, only which blocks worked or may have done    *)
(* their work is kept, and whether one ran again (history flags); an item *)
(* keeps only what a later step reads (nothing once it has ended for      *)
(* good, no block or Retry while it has no try going).                    *)
(* Counters stop at MaxCount, which only a broken rule reaches, so the    *)
(* model stays finite.                                                     *)
(***************************************************************************)
EXTENDS Integers, FiniteSets

CONSTANTS
    Items,                \* the items, 1..n in item order
    N,                    \* at most N at once
    Tries,                \* tries per item
    Blocks,               \* blocks in each item, run in order
    Wait,                 \* ticks an item waits after its failure before its next try
    GiveUp,               \* ticks after round 1 after which no try again starts
    MaxAsk,               \* the longest wait a server asks for, in ticks
    ResumeAtFailedBlock,
    TriesLimit,
    GiveUpStopsTries,
    StopEndsWaits,
    PausedGivesPlace,
    OneTryAtATime,
    WaitForOldQuery,
    NoRepeatMayHave,
    KeepHandled

VARIABLES
    state,       \* state[i]: "waiting" (no try yet), "running", "paused" (its block's own Retry waits), "ready" (that
                 \*   wait is over; it takes the next free place), "failed" (to be tried again in a later round),
                 \*   "done", "never" (not tried again), "stopped", "givenup", "notrun", "needsyou"
    tries,       \* tries[i]: the tries item i has begun
    live,        \* live[i]: the tries of item i going on now (begun, not ended)
    at,          \* at[i]: the block the try of item i is at (1 while it has no try going)
    worked,      \* worked[i]: the blocks of item i that have worked
    again,       \* (history) a block that had worked ran again
    retried,     \* retried[i]: the try of item i has used its block's own Retry
    waitLeft,    \* waitLeft[i]: ticks until item i may be tried again after its failure
    giveUpLeft,  \* ticks until the give-up time; -1 until round 1 is over
    stopping,    \* Stop was pressed
    draining,    \* draining[i]: an old query of item i may still be running at the database
    lateStart,   \* (history) a try again began at or after the give-up time
    safe,        \* the blocks marked safe to repeat (chosen at the start)
    handled,     \* the blocks whose error output is connected (chosen at the start)
    mayHave,     \* mayHave[i]: the blocks of item i, not safe to repeat, whose try may have done their work
    repeated,    \* (history) a block that may have done its work ran again
    serverWait   \* serverWait[i]: in round 1, item i waits as its server asked, and would still be waiting at the
                 \*   give-up time if round 1 ended now

vars == <<state, tries, live, at, worked, again, retried, waitLeft, giveUpLeft, stopping, draining, lateStart, safe,
          handled, mayHave, repeated, serverWait>>

BlockSet == 1..Blocks
Live == {"running", "paused", "ready"}
Final == {"done", "never", "stopped", "givenup", "notrun", "needsyou"}
Running == {i \in Items : state[i] = "running"}
MaxCount == 2 * Tries + 1
Inc(x) == IF x < MaxCount THEN x + 1 ELSE x
Max(x, y) == IF x > y THEN x ELSE y
Min(S) == CHOOSE x \in S : \A y \in S : x <= y

Init == /\ state = [i \in Items |-> "waiting"]
        /\ tries = [i \in Items |-> 0]
        /\ live = [i \in Items |-> 0]
        /\ at = [i \in Items |-> 1]
        /\ worked = [i \in Items |-> {}]
        /\ again = FALSE
        /\ retried = [i \in Items |-> FALSE]
        /\ waitLeft = [i \in Items |-> 0]
        /\ giveUpLeft = -1
        /\ stopping = FALSE
        /\ draining = [i \in Items |-> FALSE]
        /\ lateStart = FALSE
        /\ safe \in {{}, BlockSet}
        /\ handled \in SUBSET (BlockSet \ safe)
        /\ mayHave = [i \in Items |-> {}]
        /\ repeated = FALSE
        /\ serverWait = [i \in Items |-> FALSE]

\* Round 1 is over once every item has had its first try; the give-up time is counted from then.
RoundOneOver(st) == \A i \in Items : tries[i] >= 2 \/ (tries[i] = 1 /\ st[i] \notin Live)

\* The blocks of item i that a try does not run (again): those that worked and, with KeepHandled, those whose "may
\* have happened" went to their error output (RL-4, RL-14).
Kept(i) == worked[i] \union (IF KeepHandled THEN mayHave[i] \cap handled ELSE {})

\* Where a new try of item i starts: at the first block it does not keep (RL-4).
FirstToRun(i) == IF ResumeAtFailedBlock /\ BlockSet \ Kept(i) # {} THEN Min(BlockSet \ Kept(i)) ELSE 1

\* The blocks the try of item i may go on to after block b.
Rest(i, b) == {c \in BlockSet : c > b /\ (KeepHandled => c \notin Kept(i))}

\* Round 1: the first try of each item, in item order.
FirstTry(i) == /\ state[i] = "waiting"
               /\ \A j \in Items : j < i => state[j] # "waiting"

\* The next round: once round 1 and the round before are fully done, each item that failed in it, in item order,
\* none before its own wait is over.
TryAgain(i) == /\ state[i] = "failed"
               /\ giveUpLeft # -1
               /\ \A j \in Items : state[j] \in Live => tries[j] = tries[i] + 1
               /\ \A j \in Items : state[j] = "failed" => tries[j] >= tries[i]
               /\ \A j \in Items : j < i /\ state[j] = "failed" => tries[j] # tries[i]
               /\ waitLeft[i] = 0
               /\ GiveUpStopsTries => giveUpLeft > 0
               /\ WaitForOldQuery => ~draining[i]

\* A new try begins in a free place; a place goes first to an item whose own Retry wait is over.
Start(i) == /\ ~stopping
            /\ Cardinality(Running) < N
            /\ \A j \in Items : state[j] # "ready"
            /\ \/ FirstTry(i)
               \/ TryAgain(i)
               \/ ~OneTryAtATime /\ state[i] = "paused" /\ (TriesLimit => tries[i] < Tries)
            /\ state' = [state EXCEPT ![i] = "running"]
            /\ tries' = [tries EXCEPT ![i] = Inc(@)]
            /\ live' = [live EXCEPT ![i] = Inc(@)]
            /\ at' = [at EXCEPT ![i] = FirstToRun(i)]
            /\ retried' = [retried EXCEPT ![i] = FALSE]
            /\ lateStart' = (lateStart \/ (tries[i] >= 1 /\ giveUpLeft = 0))
            /\ UNCHANGED <<worked, again, waitLeft, giveUpLeft, stopping, draining, safe, handled, mayHave, repeated,
                           serverWait>>

\* The block item i is at runs (again, if it had worked or may have done its work).
Runs(i) == /\ again' = (again \/ at[i] \in worked[i])
           /\ repeated' = (repeated \/ at[i] \in mayHave[i])

\* What item i's blocks have done: the blocks that worked, those that may have done their work, and whether its old
\* query may still run.
Did(wk, mh, dr) == [worked |-> wk, mayHave |-> mh, draining |-> dr]
Same(i) == Did(worked[i], mayHave[i], draining[i])

\* What the items keep of their tries after a step (state' already taken): where each try is at, a, whether it used its
\* own Retry, r, the blocks that worked, wk, those that may have done their work, mh, whether an old query may still
\* run, dr, and the waits, wl.  An item with no try going keeps no block or Retry, as its next try starts afresh; one
\* that has ended for good keeps nothing, as nothing reads it again.  (Both keep the model small.)
Keeps(a, r, wk, mh, dr, wl) ==
    LET going(j) == state'[j] \in Live
        gone(j) == state'[j] \in Final
    IN /\ at' = [j \in Items |-> IF going(j) THEN a[j] ELSE 1]
       /\ retried' = [j \in Items |-> going(j) /\ r[j]]
       /\ worked' = [j \in Items |-> IF gone(j) THEN {} ELSE wk[j]]
       /\ mayHave' = [j \in Items |-> IF gone(j) THEN {} ELSE mh[j]]
       /\ draining' = [j \in Items |-> ~gone(j) /\ dr[j]]
       /\ waitLeft' = [j \in Items |-> IF gone(j) THEN 0 ELSE wl[j]]
KeepsAll == Keeps(at, retried, worked, mayHave, draining, waitLeft)
\* Item i's try at a, its blocks having done d, the waits wl.
KeepsDid(i, a, d, wl) == Keeps([at EXCEPT ![i] = a], retried, [worked EXCEPT ![i] = d.worked],
                               [mayHave EXCEPT ![i] = d.mayHave], [draining EXCEPT ![i] = d.draining], wl)

\* Item i's try ends, leaving it as s, to wait w ticks (as its server asked, if byServer), its blocks having done d; if
\* that ends round 1, the give-up time starts, and each item whose server's wait ends after it is given up at once
\* (RL-16).
Ends(i, s, w, byServer, d) ==
    LET st == [state EXCEPT ![i] = s]
        wl == [waitLeft EXCEPT ![i] = w]
        sw == [serverWait EXCEPT ![i] = byServer /\ w > GiveUp /\ giveUpLeft = -1]
        ends == giveUpLeft = -1 /\ RoundOneOver(st)
    IN /\ state' = IF ends /\ GiveUpStopsTries
                   THEN [j \in Items |-> IF st[j] = "failed" /\ sw[j] /\ wl[j] > GiveUp THEN "givenup" ELSE st[j]]
                   ELSE st
       /\ live' = [live EXCEPT ![i] = @ - 1]
       /\ KeepsDid(i, at[i], d, wl)
       /\ giveUpLeft' = IF ends THEN GiveUp ELSE giveUpLeft
       /\ serverWait' = IF ends THEN [j \in Items |-> FALSE] ELSE sw

\* Item i's try goes on after block b to its next block, its blocks having done d; after its last, the item is done.
GoesOn(i, b, d) == IF Rest(i, b) = {}
                   THEN Ends(i, "done", 0, FALSE, d)
                   ELSE /\ UNCHANGED <<state, live, giveUpLeft, serverWait>>
                        /\ KeepsDid(i, Min(Rest(i, b)), d, waitLeft)

\* The block item i is at works.
Works(i) == /\ state[i] = "running"
            /\ Runs(i)
            /\ GoesOn(i, at[i], Did(worked[i] \union {at[i]}, mayHave[i], draining[i]))
            /\ UNCHANGED <<tries, stopping, lateStart, safe, handled>>

\* The block item i is at fails, having done "nothing" or "may" have done its work, the server asking to wait ask
\* ticks (0: no ask); by its Timeout, its query may still be running.  Handled, the item goes on; else a "may have
\* happened" not safe to repeat needs you; else the try fails there, and the item is not tried again after its last
\* try, nor once its own wait would end after the give-up time.
Fails(i, timeout, o, ask) ==
    LET b == at[i]
        may == o = "may" /\ b \notin safe
        late == GiveUpStopsTries /\ giveUpLeft # -1 /\ (giveUpLeft = 0 \/ (ask > Wait /\ ask > giveUpLeft))
        d == Did(worked[i], IF may THEN mayHave[i] \union {b} ELSE mayHave[i], draining[i] \/ timeout)
    IN /\ ~stopping
       /\ state[i] = "running"
       /\ timeout => ask = 0 /\ b \notin handled
       /\ Runs(i)
       /\ CASE b \in handled -> GoesOn(i, b, d)
            [] may /\ NoRepeatMayHave -> Ends(i, "needsyou", 0, FALSE, d)
            [] TriesLimit /\ tries[i] >= Tries -> Ends(i, "never", 0, FALSE, d)
            [] late -> Ends(i, "givenup", 0, FALSE, d)
            [] OTHER -> Ends(i, "failed", Max(Wait, ask), ask > Wait, d)
       /\ UNCHANGED <<tries, stopping, lateStart, safe, handled>>

\* The block item i is at fails with an error that can never work: the item is not tried again.
FailsForGood(i) == /\ ~stopping
                   /\ state[i] = "running"
                   /\ Runs(i)
                   /\ Ends(i, "never", 0, FALSE, Same(i))
                   /\ UNCHANGED <<tries, stopping, lateStart, safe, handled>>

\* The block item i is at fails and its own Retry waits (once per try here): the item pauses.
Pause(i) == /\ ~stopping \/ ~StopEndsWaits
            /\ state[i] = "running"
            /\ ~retried[i]
            /\ Runs(i)
            /\ state' = [state EXCEPT ![i] = "paused"]
            /\ retried' = [retried EXCEPT ![i] = TRUE]
            /\ UNCHANGED <<tries, live, at, worked, waitLeft, giveUpLeft, stopping, draining, lateStart, safe, handled,
                           mayHave, serverWait>>

\* That wait is over: the block runs again in the same try.
Resume(i) == /\ state[i] = "paused"
             /\ state' = [state EXCEPT ![i] = IF PausedGivesPlace THEN "ready" ELSE "running"]
             /\ UNCHANGED <<tries, live, at, worked, again, retried, waitLeft, giveUpLeft, stopping, draining,
                            lateStart, safe, handled, mayHave, repeated, serverWait>>

TakePlace(i) == /\ state[i] = "ready"
                /\ Cardinality(Running) < N
                /\ state' = [state EXCEPT ![i] = "running"]
                /\ UNCHANGED <<tries, live, at, worked, again, retried, waitLeft, giveUpLeft, stopping, draining,
                               lateStart, safe, handled, mayHave, repeated, serverWait>>

\* Stop leaves an item that needs you as it is.
Stop == /\ ~stopping
        /\ stopping' = TRUE
        /\ IF StopEndsWaits
           THEN /\ state' = [i \in Items |-> CASE state[i] = "waiting" -> "notrun"
                                               [] state[i] \in {"failed", "paused", "ready"} -> "stopped"
                                               [] OTHER -> state[i]]
                /\ live' = [i \in Items |-> IF state[i] \in {"paused", "ready"} THEN live[i] - 1 ELSE live[i]]
                /\ serverWait' = [i \in Items |-> FALSE]
           ELSE UNCHANGED <<state, live, serverWait>>
        /\ KeepsAll
        /\ UNCHANGED <<tries, again, giveUpLeft, lateStart, safe, handled, repeated>>

\* A try that Stop ended.
EndByStop(i) == /\ stopping
                /\ state[i] = "running"
                /\ state' = [state EXCEPT ![i] = IF StopEndsWaits THEN "stopped" ELSE "failed"]
                /\ live' = [live EXCEPT ![i] = @ - 1]
                /\ KeepsAll
                /\ UNCHANGED <<tries, again, giveUpLeft, stopping, lateStart, safe, handled, repeated, serverWait>>

\* The give-up time has come: an item still failing is given up.
GiveUpItem(i) == /\ GiveUpStopsTries
                 /\ giveUpLeft = 0
                 /\ state[i] = "failed"
                 /\ state' = [state EXCEPT ![i] = "givenup"]
                 /\ KeepsAll
                 /\ UNCHANGED <<tries, live, again, giveUpLeft, stopping, lateStart, safe, handled, repeated,
                                serverWait>>

\* The database stopped working on the old query of item i (or Taskloom closed the connection).
QueryGone(i) == /\ draining[i]
                /\ draining' = [draining EXCEPT ![i] = FALSE]
                /\ UNCHANGED <<state, tries, live, at, worked, again, retried, waitLeft, giveUpLeft, stopping,
                               lateStart, safe, handled, mayHave, repeated, serverWait>>

\* (serverWait keeps only the waits that would still end after the give-up time: a shorter one never will again.)
Tick == /\ waitLeft' = [i \in Items |-> IF waitLeft[i] > 0 THEN waitLeft[i] - 1 ELSE 0]
        /\ giveUpLeft' = IF giveUpLeft > 0 THEN giveUpLeft - 1 ELSE giveUpLeft
        /\ serverWait' = [i \in Items |-> serverWait[i] /\ waitLeft'[i] > GiveUp]
        /\ UNCHANGED <<state, tries, live, at, worked, again, retried, stopping, draining, lateStart, safe, handled,
                       mayHave, repeated>>

Next == \/ Tick
        \/ Stop
        \/ \E i \in Items : \/ Start(i)
                            \/ Works(i)
                            \/ \E o \in {"nothing", "may"}, ask \in 0..MaxAsk : Fails(i, FALSE, o, ask)
                            \/ \E o \in {"nothing", "may"} : Fails(i, TRUE, o, 0)
                            \/ FailsForGood(i)
                            \/ Pause(i)
                            \/ Resume(i)
                            \/ TakePlace(i)
                            \/ EndByStop(i)
                            \/ GiveUpItem(i)
                            \/ QueryGone(i)

Spec == Init /\ [][Next]_vars /\ WF_vars(Next)

-----------------------------------------------------------------------------
\* RL-9: no more than N run at once, retries included; an item waiting for its own Retry or its next round takes no
\* place.
AtMostN == Cardinality(Running) <= N

\* RL-9: no item ever runs twice at the same time.
NoItemTwice == \A i \in Items : live[i] <= 1

\* RL-11: a new try never starts while the old query may still be running.
NoTryWhileDraining == \A i \in Items : draining[i] => state[i] \notin Live

\* RL-4: a block that worked is not run again.
NoWorkedBlockAgain == ~again

\* RL-7: up to the set number of tries per item.
TriesBounded == \A i \in Items : tries[i] <= Tries

\* RL-3, RL-7: once the give-up time (counted from the end of round 1) has come, no new try starts.
NoStartAfterGiveUp == ~lateStart

\* RL-8: after Stop nothing waits: no item waits for its first try, its block's own Retry or a place.
NothingWaitsAfterStop == stopping => \A i \in Items : state[i] \notin {"waiting", "paused", "ready"}

\* RL-8: after Stop, an unfinished item is shown as stopped, not as failed.
StoppedNotFailed == stopping => \A i \in Items : state[i] # "failed"

\* RL-14: a block that may have done its work is never run again by itself, unless it is marked safe to repeat.
NoMayHaveAgain == ~repeated

\* RL-14: an item that needs you stays so: not tried again, not given up, not stopped.
NeedsYouFinal == [][\A i \in Items : state[i] = "needsyou" => state'[i] = "needsyou"]_vars

\* RL-7: it always ends: every item ends done, not tried again, stopped, given up, not run or needing you.
AlwaysEnds == <>(\A i \in Items : state[i] \in Final)
=============================================================================
