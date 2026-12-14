# MiniFlow vs Temporal: Execution Models

## 1. Purpose
Both systems coordinate long-running work that must survive process crashes.
MiniFlow is a single-machine engine for DAGs of container jobs. Temporal is a
distributed platform for durable, arbitrary workflow code. This document
compares how each rebuilds a correct view of an unfinished execution.

## 2. Concepts
- Workflow vs activity: Temporal separates deterministic logic (workflow) from
  side-effecting work (activity). MiniFlow's scheduler plays the workflow role
  and containerised jobs play the activity role.
- Event history: Temporal records every event append-only; current state is
  derived. MiniFlow records current state and per-attempt rows.
- Durable timers: persisted by the Temporal server. MiniFlow keeps retry waits
  in memory.

## 3. How each system recovers
MiniFlow (reconciliation): after a crash, `recover` claims runs with a stale
heartbeat, reads job states from SQLite, and compares each RUNNING job with its
retained Docker container. Exited -> adopt the result. Running -> wait.
Created -> rerun. Missing -> rerun only if `idempotent: true`, else fail as
UNKNOWN_OUTCOME.

Temporal (replay): a worker re-executes the workflow function from the start
against the recorded history. Recorded results are returned without re-running
activities. New commands beyond the history are scheduled as new work. If the
code issues commands that differ from history, replay fails with a
non-determinism error.

## 4. Comparison table
(Insert the table from Part 2 of the Day 12 notes.)

## 5. Where each approach is stronger
MiniFlow can adopt a result from the outside world (an exited container),
which narrows the "finished but unrecorded" gap for container jobs. Temporal
cannot inspect arbitrary activity side effects, so it times out and retries,
relying on idempotency.
Temporal supports dynamic logic, durable timers, a full audit trail and
multi-machine scale. MiniFlow supports only static DAGs on one machine and
loses retry waits on a crash.

## 6. Why latest status is not replay
(Summarise the five losses: order, intermediate values, decisions, timing,
ambiguity. Explain that MiniFlow works because its scheduler is a pure function
of (graph, states) and would need new tables for every new branching construct.)

## 7. Shared limit: exactly-once is impossible
Both are at-least-once for external side effects. A payment job can complete
and lose its acknowledgment in either system. The defence is the same: an
idempotency key or check-before-act inside the job.

## 8. What I would change in MiniFlow
1. Persist retry deadlines (a durable timer) so recovery honours backoff.
2. Append-only event table so "why" can be answered after the fact.
3. Per-job lease with heartbeat instead of one run-level heartbeat.
4. Idempotency key passed to jobs (e.g. RUN_ID + JOB_ID + attempt) as an
   environment variable.