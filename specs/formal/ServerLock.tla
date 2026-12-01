------------------------------ MODULE ServerLock ------------------------------
(***************************************************************************)
(* Credentials on a server (docs/promises/server-credentials.yaml, SV-2,   *)
(* SV-4; scheduler.yaml SCH-6, SCH-9): the lock of a server's scheduler.  *)
(*                                                                         *)
(* A small model of its own: it does not extend SchedulerService.tla.     *)
(* Scheduler processes (lives) start locked, because the cards file        *)
(* exists and the key is never on disk; a newer one may take over, one may *)
(* be stopped and another started.  The PC gives the live one the key.    *)
(* Two flows are due at every tick: "secret" needs a secret Taskloom sees  *)
(* before it starts, "plain" needs none.  A check of the live life handles *)
(* each flow's times due since its last handled time (`last`, on disk, so  *)
(* a later life inherits it) by the flow's Misfire; while locked, the      *)
(* secret flow is left out (its times are held).                           *)
(*                                                                         *)
(* The design rules are switches, so each invariant can be shown to fail   *)
(* without its rule (tests/test_server_lock_model.py):                     *)
(*  - HoldWhileLocked: a run that needs a secret does not start while      *)
(*    locked (SV-4);                                                       *)
(*  - KeepHeldTimes: a held flow's `last` does not move while locked, so   *)
(*    its times count as missed at the unlock (SV-4, SCH-9);               *)
(*  - KeyLeavesWithProcess: the key is in the process's memory only, gone  *)
(*    when it stops or is taken over (SV-2);                               *)
(*  - UnlockAtCheck: the cards an unlock opened apply at the next check    *)
(*    (with the times it handles and writes down), never in between (B2).  *)
(*                                                                         *)
(* Abstracted: time is ticks, one due time per tick per flow; a time       *)
(* handled at its own tick is on time; a wrong key changes nothing and is  *)
(* not modelled; runs end at once; the PC's keeper is any Unlock step.     *)
(***************************************************************************)
EXTENDS Naturals

CONSTANTS
    MaxTime,               \* each flow is due at times 1..MaxTime
    MaxLives,              \* scheduler processes started: by hand, by the PC, by a takeover
    Misfires,              \* the Misfire settings a flow may have
    HoldWhileLocked,
    KeepHeldTimes,
    KeyLeavesWithProcess,
    UnlockAtCheck

Flows == {"secret", "plain"}
Times == 1..MaxTime
Lives == 1..MaxLives

VARIABLES
    now,           \* the clock: the latest due time that has come (0: none yet)
    started,       \* how many lives have started
    alive,         \* alive[l]: life l runs
    key,           \* key[l]: life l holds the key in its memory (unlocked)
    last,          \* last[f]: the newest time of f handled (schedule_state, on disk)
    begun,         \* begun[f][t]: how many runs began for time t of f
    skipped,       \* skipped[f]: the times of f skipped as missed (and told)
    lockedStarts,  \* <<f, t>>: a run that needs a secret begun while its life was locked
    fresh,         \* the live life has checked since anything else happened
    misfire        \* each flow's Misfire

vars == <<now, started, alive, key, last, begun, skipped, lockedStarts, fresh, misfire>>

Live == {l \in Lives : alive[l]}
Locked == \E l \in Live : ~key[l]

Init == /\ now = 0
        /\ started = 0
        /\ alive = [l \in Lives |-> FALSE]
        /\ key = [l \in Lives |-> FALSE]
        /\ last = [f \in Flows |-> 0]
        /\ begun = [f \in Flows |-> [t \in Times |-> 0]]
        /\ skipped = [f \in Flows |-> {}]
        /\ lockedStarts = {}
        /\ fresh = FALSE
        /\ misfire \in [Flows -> Misfires]

Due(f) == {t \in Times : last[f] < t /\ t <= now}

\* The times of f a check begins, by its Misfire; the others due are skipped as missed.
ToRun(f) == CASE misfire[f] = "catch_up" -> Due(f)
              [] misfire[f] = "run_once" -> IF Due(f) = {} THEN {} ELSE {now}
              [] OTHER -> Due(f) \cap {now}   \* skip: only a time on time

\* Whether life l's check handles f now.
Handles(l, f) == f = "plain" \/ key[l] \/ ~HoldWhileLocked

Tick == /\ now < MaxTime
        /\ now' = now + 1
        /\ fresh' = FALSE
        /\ UNCHANGED <<started, alive, key, last, begun, skipped, lockedStarts, misfire>>

\* A scheduler starts (by hand, or the PC starts it): the file exists, the key is not on disk, so it is locked.
Start == /\ Live = {}
         /\ started < MaxLives
         /\ started' = started + 1
         /\ alive' = [alive EXCEPT ![started + 1] = TRUE]
         /\ fresh' = FALSE
         /\ UNCHANGED <<now, key, last, begun, skipped, lockedStarts, misfire>>

\* A newer Taskloom stops the live one and runs in its place, locked.
TakeOver == /\ Live # {}
            /\ started < MaxLives
            /\ started' = started + 1
            /\ alive' = [l \in Lives |-> l = started + 1]
            /\ key' = IF KeyLeavesWithProcess THEN [l \in Lives |-> FALSE] ELSE key
            /\ fresh' = FALSE
            /\ UNCHANGED <<now, last, begun, skipped, lockedStarts, misfire>>

Stop == \E l \in Live :
            /\ alive' = [alive EXCEPT ![l] = FALSE]
            /\ key' = IF KeyLeavesWithProcess THEN [key EXCEPT ![l] = FALSE] ELSE key
            /\ fresh' = FALSE
            /\ UNCHANGED <<now, started, last, begun, skipped, lockedStarts, misfire>>

\* The PC gives the live life the key (again: B3).
Unlock == \E l \in Live :
            /\ key' = [key EXCEPT ![l] = TRUE]
            /\ begun' = IF UnlockAtCheck THEN begun
                        ELSE [f \in Flows |-> [t \in Times |->   \* (held times begun at once, not written down)
                                IF f = "secret" /\ ~key[l] /\ t \in ToRun(f) THEN begun[f][t] + 1 ELSE begun[f][t]]]
            /\ fresh' = FALSE
            /\ UNCHANGED <<now, started, alive, last, skipped, lockedStarts, misfire>>

\* One check of the live life: one transaction per flow, here one step.
Check == \E l \in Live :
            LET hs == {f \in Flows : Handles(l, f)}
            IN /\ begun' = [f \in Flows |-> [t \in Times |->
                                IF f \in hs /\ t \in ToRun(f) THEN begun[f][t] + 1 ELSE begun[f][t]]]
               /\ skipped' = [f \in Flows |-> IF f \in hs THEN skipped[f] \cup (Due(f) \ ToRun(f)) ELSE skipped[f]]
               /\ last' = [f \in Flows |-> IF f \in hs \/ ~KeepHeldTimes THEN now ELSE last[f]]
               /\ lockedStarts' = lockedStarts \cup
                                  {<<f, t>> \in {"secret"} \X Times : f \in hs /\ ~key[l] /\ t \in ToRun(f)}
               /\ fresh' = TRUE
               /\ UNCHANGED <<now, started, alive, key, misfire>>

Next == Tick \/ Start \/ TakeOver \/ Stop \/ Unlock \/ Check

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
\* SV-4: no run that needs a secret begins in a locked life.
NoSecretRunWhileLocked == lockedStarts = {}

\* SV-2: the key exists only in the memory of a live life.
KeyOnlyInALiveLife == \A l \in Lives : key[l] => alive[l]

\* SV-4, SCH-6: each due time is begun at most once, across unlocks, takeovers and stops.
AtMostOnce == \A f \in Flows, t \in Times : begun[f][t] <= 1

\* SV-4, SCH-9: once an unlocked life has checked, every time of every flow that has come was begun or skipped as
\* missed (its Misfire decided); a flow that needs no secret is handled so while locked too. None is lost.
Handled(f, t) == begun[f][t] > 0 \/ t \in skipped[f]
NoneLost == fresh => \A f \in Flows : (f = "plain" \/ ~Locked) => \A t \in 1..now : Handled(f, t)
=============================================================================
