---------------------------- MODULE TraceServerLock ----------------------------
(***************************************************************************)
(* Trace validation: is a behaviour the real code showed a behaviour of    *)
(* ServerLock?  tests/test_server_lock_model.py drives taskloom/scheduler.py*)
(* on a server (the real Scheduler, its unlock, stand-in run processes)    *)
(* and writes what happened as the module ServerLockTrace:                 *)
(*  - Setup: each flow's Misfire;                                          *)
(*  - Trace: the events, in order.  Each names an action of the model and  *)
(*    what the code showed just after it: the clock, whether a scheduler   *)
(*    lives and is locked (its heartbeat), each flow's schedule_state.last *)
(*    and the runs begun for each time.                                    *)
(* As in TraceSchedulerService.tla, TLC checks the invariant               *)
(* TraceIncomplete: "Invariant TraceIncomplete is violated" means the      *)
(* trace MATCHES; "No error has been found" means it does not.             *)
(***************************************************************************)
EXTENDS ServerLock, ServerLockTrace, Sequences

VARIABLE i   \* the next event of the trace to match

Shown == [now |-> now, live |-> Live # {}, locked |-> Locked, last |-> last, begun |-> begun]

ShowsAfter(e) == \A k \in DOMAIN e.state : e.state[k] = Shown'[k]

Step(e) ==
    \/ e.kind = "Tick" /\ Tick
    \/ e.kind = "Start" /\ Start
    \/ e.kind = "TakeOver" /\ TakeOver
    \/ e.kind = "Stop" /\ Stop
    \/ e.kind = "Unlock" /\ Unlock
    \/ e.kind = "Check" /\ Check

TraceInit == /\ Init
             /\ misfire = Setup.misfire
             /\ i = 1

TraceNext == /\ i <= Len(Trace)
             /\ Step(Trace[i])
             /\ ShowsAfter(Trace[i])
             /\ i' = i + 1

TraceSpec == TraceInit /\ [][TraceNext]_<<vars, i>>

\* Violated exactly when the whole trace is matched (see above).
TraceIncomplete == i <= Len(Trace)
=============================================================================
