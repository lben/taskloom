------------------------------ MODULE ItemRounds ------------------------------
(***************************************************************************)
(* Reliable queries and groups (docs/promises/reliable-io.yaml, RL-3,     *)
(* RL-4, RL-7, RL-8, RL-9, RL-11): the items of a group (a Loop's items, a *)
(* Splitter's lines, a Merger's each-line runs) with "If one fails" set to *)
(* "try it again after the others" (taskloom/rounds.py drives it).        *)
(*                                                                         *)
(* Round 1 gives every item its first try, in item order, at most N at    *)
(* once.  Once a round is fully done, the next gives each item that       *)
(* failed in it another try, in item order (no overtaking), each after    *)
(* its wait (counted from its own failure).  The give-up time is counted  *)
(* from the end of round 1 and limits only the tries again.  An item's    *)
(* try runs its blocks in order; a block can work, fail (the try fails     *)
(* there), fail by its Timeout (its query may then still be running at    *)
(* the database), fail with an error that can never work (not tried       *)
(* again), or wait for its own Retry (the item pauses, then takes the     *)
(* next free place).  Stop may be pressed at any moment.                  *)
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
(*    may still be running at the database (NoTryWhileDraining, RL-11).   *)
(*                                                                         *)
(* Abstracted: time is ticks.  Wait and GiveUp are counted in ticks;      *)
(* waitLeft and giveUpLeft count down to 0, so only how much is left is   *)
(* kept (taskloom/rounds.py compares times in seconds; one tick of the    *)
(* model is the trace's minute).  A try takes any number of ticks.  The   *)
(* group is closed from the start (all its items are known).  Only this   *)
(* mode is modelled: "stop" and "go on with the others" never try again.  *)
(* The code gives an item whose old query may still be running no new    *)
(* try at all; the model lets it wait until the query is gone, which      *)
(* allows more behaviours.  Of the runs of an item's blocks, only which    *)
(* blocks worked is kept, and whether one that had worked ran again (the  *)
(* design's runs counter, as a history flag).  Counters stop at MaxCount, *)
(* which only a broken rule reaches, so the model stays finite.           *)
(***************************************************************************)
EXTENDS Integers, FiniteSets

CONSTANTS
    Items,                \* the items, 1..n in item order
    N,                    \* at most N at once
    Tries,                \* tries per item
    Blocks,               \* blocks in each item, run in order
    Wait,                 \* ticks an item waits after its failure before its next try
    GiveUp,               \* ticks after round 1 after which no try again starts
    ResumeAtFailedBlock,
    TriesLimit,
    GiveUpStopsTries,
    StopEndsWaits,
    PausedGivesPlace,
    OneTryAtATime,
    WaitForOldQuery

VARIABLES
    state,       \* state[i]: "waiting" (no try yet), "running", "paused" (its block's own Retry waits), "ready" (that
                 \*   wait is over; it takes the next free place), "failed" (to be tried again in a later round),
                 \*   "done", "never" (not tried again), "stopped", "givenup", "notrun"
    tries,       \* tries[i]: the tries item i has begun
    live,        \* live[i]: the tries of item i going on now (begun, not ended)
    at,          \* at[i]: the block the try of item i is at
    worked,      \* worked[i]: the blocks of item i that have worked
    again,       \* (history) a block that had worked ran again
    retried,     \* retried[i]: the try of item i has used its block's own Retry
    waitLeft,    \* waitLeft[i]: ticks until item i may be tried again after its failure
    giveUpLeft,  \* ticks until the give-up time; -1 until round 1 is over
    stopping,    \* Stop was pressed
    draining,    \* draining[i]: an old query of item i may still be running at the database
    lateStart    \* (history) a try again began at or after the give-up time

vars == <<state, tries, live, at, worked, again, retried, waitLeft, giveUpLeft, stopping, draining, lateStart>>

BlockSet == 1..Blocks
Live == {"running", "paused", "ready"}
Final == {"done", "never", "stopped", "givenup", "notrun"}
Running == {i \in Items : state[i] = "running"}
MaxCount == 2 * Tries + 1
Inc(x) == IF x < MaxCount THEN x + 1 ELSE x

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

\* Round 1 is over once every item has had its first try; the give-up time is counted from then.
RoundOneOver(st) == \A i \in Items : tries[i] >= 2 \/ (tries[i] = 1 /\ st[i] \notin Live)
ClockAfter(st) == IF giveUpLeft = -1 /\ RoundOneOver(st) THEN GiveUp ELSE giveUpLeft

\* Where a new try of item i starts: at the first block that has not worked (RL-4).
FirstToRun(i) == IF ResumeAtFailedBlock
                 THEN CHOOSE b \in BlockSet : b \notin worked[i] /\ \A c \in 1..(b - 1) : c \in worked[i]
                 ELSE 1

\* Round 1: the first try of each item, in item order.
FirstTry(i) == /\ state[i] = "waiting"
               /\ \A j \in Items : j < i => state[j] # "waiting"

\* The next round: once round 1 and the round before are fully done, each item that failed in it, in item order,
\* none before its wait is over.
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
            /\ UNCHANGED <<worked, again, waitLeft, giveUpLeft, stopping, draining>>

\* The block item i is at works; after its last block, the item is done.
Works(i) == LET b == at[i] IN
            /\ state[i] = "running"
            /\ again' = (again \/ b \in worked[i])
            /\ worked' = [worked EXCEPT ![i] = @ \union {b}]
            /\ IF b = Blocks
               THEN /\ state' = [state EXCEPT ![i] = "done"]
                    /\ live' = [live EXCEPT ![i] = @ - 1]
                    /\ giveUpLeft' = ClockAfter(state')
                    /\ UNCHANGED at
               ELSE /\ at' = [at EXCEPT ![i] = b + 1]
                    /\ UNCHANGED <<state, live, giveUpLeft>>
            /\ UNCHANGED <<tries, retried, waitLeft, stopping, draining, lateStart>>

\* The block item i is at fails, so its try fails there; by its Timeout, its query may still be running.
Fails(i, timeout) ==
    LET last == TriesLimit /\ tries[i] >= Tries
    IN /\ ~stopping
       /\ state[i] = "running"
       /\ again' = (again \/ at[i] \in worked[i])
       /\ state' = [state EXCEPT ![i] = IF last THEN "never" ELSE "failed"]
       /\ waitLeft' = [waitLeft EXCEPT ![i] = IF last THEN 0 ELSE Wait]
       /\ live' = [live EXCEPT ![i] = @ - 1]
       /\ draining' = [draining EXCEPT ![i] = @ \/ timeout]
       /\ giveUpLeft' = ClockAfter(state')
       /\ UNCHANGED <<tries, at, worked, retried, stopping, lateStart>>

\* The block item i is at fails with an error that can never work: the item is not tried again.
FailsForGood(i) == /\ ~stopping
                   /\ state[i] = "running"
                   /\ again' = (again \/ at[i] \in worked[i])
                   /\ state' = [state EXCEPT ![i] = "never"]
                   /\ live' = [live EXCEPT ![i] = @ - 1]
                   /\ giveUpLeft' = ClockAfter(state')
                   /\ UNCHANGED <<tries, at, worked, retried, waitLeft, stopping, draining, lateStart>>

\* The block item i is at fails and its own Retry waits (once per try here): the item pauses.
Pause(i) == /\ ~stopping \/ ~StopEndsWaits
            /\ state[i] = "running"
            /\ ~retried[i]
            /\ again' = (again \/ at[i] \in worked[i])
            /\ state' = [state EXCEPT ![i] = "paused"]
            /\ retried' = [retried EXCEPT ![i] = TRUE]
            /\ UNCHANGED <<tries, live, at, worked, waitLeft, giveUpLeft, stopping, draining, lateStart>>

\* That wait is over: the block runs again in the same try.
Resume(i) == /\ state[i] = "paused"
             /\ state' = [state EXCEPT ![i] = IF PausedGivesPlace THEN "ready" ELSE "running"]
             /\ UNCHANGED <<tries, live, at, worked, again, retried, waitLeft, giveUpLeft, stopping, draining,
                            lateStart>>

TakePlace(i) == /\ state[i] = "ready"
                /\ Cardinality(Running) < N
                /\ state' = [state EXCEPT ![i] = "running"]
                /\ UNCHANGED <<tries, live, at, worked, again, retried, waitLeft, giveUpLeft, stopping, draining,
                               lateStart>>

Stop == /\ ~stopping
        /\ stopping' = TRUE
        /\ IF StopEndsWaits
           THEN /\ state' = [i \in Items |-> CASE state[i] = "waiting" -> "notrun"
                                               [] state[i] \in {"failed", "paused", "ready"} -> "stopped"
                                               [] OTHER -> state[i]]
                /\ live' = [i \in Items |-> IF state[i] \in {"paused", "ready"} THEN live[i] - 1 ELSE live[i]]
           ELSE UNCHANGED <<state, live>>
        /\ UNCHANGED <<tries, at, worked, again, retried, waitLeft, giveUpLeft, draining, lateStart>>

\* A try that Stop ended.
EndByStop(i) == /\ stopping
                /\ state[i] = "running"
                /\ state' = [state EXCEPT ![i] = IF StopEndsWaits THEN "stopped" ELSE "failed"]
                /\ live' = [live EXCEPT ![i] = @ - 1]
                /\ UNCHANGED <<tries, at, worked, again, retried, waitLeft, giveUpLeft, stopping, draining, lateStart>>

\* The give-up time has come: an item still failing is given up.
GiveUpItem(i) == /\ GiveUpStopsTries
                 /\ giveUpLeft = 0
                 /\ state[i] = "failed"
                 /\ state' = [state EXCEPT ![i] = "givenup"]
                 /\ UNCHANGED <<tries, live, at, worked, again, retried, waitLeft, giveUpLeft, stopping, draining,
                                lateStart>>

\* The database stopped working on the old query of item i (or Taskloom closed the connection).
QueryGone(i) == /\ draining[i]
                /\ draining' = [draining EXCEPT ![i] = FALSE]
                /\ UNCHANGED <<state, tries, live, at, worked, again, retried, waitLeft, giveUpLeft, stopping,
                               lateStart>>

Tick == /\ waitLeft' = [i \in Items |-> IF waitLeft[i] > 0 THEN waitLeft[i] - 1 ELSE 0]
        /\ giveUpLeft' = IF giveUpLeft > 0 THEN giveUpLeft - 1 ELSE giveUpLeft
        /\ UNCHANGED <<state, tries, live, at, worked, again, retried, stopping, draining, lateStart>>

Next == \/ Tick
        \/ Stop
        \/ \E i \in Items : \/ Start(i)
                            \/ Works(i)
                            \/ Fails(i, FALSE)
                            \/ Fails(i, TRUE)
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

\* RL-7: it always ends: every item ends done, not tried again, stopped, given up or not run.
AlwaysEnds == <>(\A i \in Items : state[i] \in Final)
=============================================================================
