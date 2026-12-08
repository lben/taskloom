---------------------------- MODULE TraceItemRounds ----------------------------
(***************************************************************************)
(* Trace validation: is a behaviour the real code showed a behaviour of    *)
(* ItemRounds?  tests/test_item_rounds_model.py drives taskloom/rounds.py  *)
(* (Rounds, "try it again after the others") with random finishes,         *)
(* failures (some with a server's ask), tries that end as "needs you",    *)
(* pauses for a block's own Retry, Stop and minutes passing, and writes    *)
(* what happened as the module ItemRoundsTrace:                            *)
(*  - Trace: the events, in order.  Each names an action of the model, the *)
(*    item it is about (0: none), the server's ask of a Fail (in minutes; *)
(*    0: none), and what the code showed just after it: each item's state *)
(*    and its tries.  A Tick is one minute (the trace's wait is 1 minute  *)
(*    and its give-up time 3 minutes).                                     *)
(* Rounds does not see an item's blocks, so the trace's model has one      *)
(* block per item (TraceItemRounds.cfg), neither safe to repeat nor        *)
(* handled: "needs you" is a try that may have done its work.  As in       *)
(* TraceServerLock.tla, TLC checks the invariant TraceIncomplete:          *)
(* "Invariant TraceIncomplete is violated" means the trace MATCHES; "No    *)
(* error has been found" means it does not.                                *)
(***************************************************************************)
EXTENDS ItemRounds, ItemRoundsTrace, Sequences

VARIABLE seen   \* the next event of the trace to match

ShowsAfter(ev) == \A x \in Items : ev.state[x] = state'[x] /\ ev.tries[x] = tries'[x]

Step(ev) ==
    \/ ev.kind = "Tick" /\ Tick
    \/ ev.kind = "Stop" /\ Stop
    \/ ev.kind = "Start" /\ Start(ev.item)
    \/ ev.kind = "TakePlace" /\ TakePlace(ev.item)
    \/ ev.kind = "Finish" /\ Works(ev.item)
    \/ ev.kind = "Fail" /\ Fails(ev.item, FALSE, "nothing", ev.ask)
    \/ ev.kind = "NeedsYou" /\ Fails(ev.item, FALSE, "may", 0)
    \/ ev.kind = "FailForGood" /\ FailsForGood(ev.item)
    \/ ev.kind = "Pause" /\ Pause(ev.item)
    \/ ev.kind = "Resume" /\ Resume(ev.item)
    \/ ev.kind = "Stopped" /\ EndByStop(ev.item)
    \/ ev.kind = "GiveUp" /\ GiveUpItem(ev.item)

TraceInit == /\ Init
             /\ safe = {}
             /\ handled = {}
             /\ seen = 1

TraceNext == /\ seen <= Len(Trace)
             /\ Step(Trace[seen])
             /\ ShowsAfter(Trace[seen])
             /\ seen' = seen + 1

TraceSpec == TraceInit /\ [][TraceNext]_<<vars, seen>>

\* Violated exactly when the whole trace is matched (see above).
TraceIncomplete == seen <= Len(Trace)
=============================================================================
