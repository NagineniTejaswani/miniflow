# MiniFlow Architecture

## 1. What MiniFlow does

MiniFlow reads a YAML workflow, validates it, runs its jobs in Docker
containers in dependency order (in parallel where possible), saves every
run to SQLite, and can recover after the engine crashes.

## 2. System overview

 workflow.yaml                 CLI: validate | run | status | logs | cancel | recover
      │                                         │
      ▼                                         ▼
 ┌─────────┐   ┌───────────┐         ┌─────────────────────┐
 │ Parser  │──►│ Validator │         │ StateStore (SQLite) │◄── status / logs
 │ (YAML)  │   │ (schema,  │         │  runs               │
 └─────────┘   │  cycles)  │         │  job_executions     │
               └─────┬─────┘         │  job_attempts       │
                     ▼               └──────────▲──────────┘
              ┌──────────────┐                  │ Recorder interface
              │  Scheduler   │──────────────────┘ (one transaction per change)
              │ states, deps,│
              │ retries,     │── Executor interface ──┐
              │ cancel       │                        ▼
              └──────┬───────┘               ┌───────────────────┐
       thread pool   │ (max concurrency)     │ DockerJobExecutor │
                     ▼                       │ (adapter)         │
        ┌────────────────────────┐           └─────────┬─────────┘
        │ jobs run in parallel   │                     ▼
        │ [container][container] │◄──────── Docker daemon (limits, labels,
        └───────────┬────────────┘          no network, SIGTERM → SIGKILL)
                    ▼
        shared workspace: runs/<run-id>/workspace/


## 3. Components and responsibilities

| File | Responsibility |
|---|---|
| `models.py` | Workflow and Job schema (Pydantic), `JobState` enum |
| `parser.py` | Loads YAML, rejects duplicate keys, schema errors, unknown dependencies, cycles |
| `scheduler.py` | Cycle detection (Kahn's algorithm), READY rule, state transitions, retries, cancellation, resume. **No Docker or SQLite imports** |
| `executor.py` | Executor interface, `JobResult`, `FailureKind`, `FakeExecutor` |
| `docker_executor.py` | Runs one container with limits, captures output, stops gracefully, adapter to the scheduler, Docker lookup for recovery |
| `retry.py` | Retry policy and backoff maths (pure logic) |
| `recorder.py` | Interface through which the scheduler reports state changes |
| `storage.py` | SQLite state store, one transaction per change |
| `workspace.py` | Creates a unique workspace folder per run |
| `timeline.py` | Records job start and end times |
| `cancel.py` | Background thread: heartbeat and cross-process cancel |
| `recovery.py` | Reconciles SQLite with Docker after a crash |
| `faults.py` | Fault injection wrapper for retry testing |
| `cli.py` | The six commands |

## 4. Data flow of `miniflow run`


1. Parse and validate the YAML          (stop here if invalid; nothing is created)
2. Create runs/<run-id>/workspace, copy --input into it
3. Save the run and all jobs as PENDING (SQLite)
4. Scheduler loop:
     start READY jobs (up to max concurrency)
     save RUNNING before starting each container
     wait for any job to finish
     save the result (and skipped jobs) in ONE transaction
     remove the container only AFTER the result is saved
5. Save the final run status
6. Print states, logs, and timeline


## 5. Job states


PENDING → READY → RUNNING → SUCCESS
                     │
                     ├─ fail, attempts left ──► RETRYING ──(wait over)──► RUNNING
                     ├─ fail, no attempts left ► FAILED ──► downstream SKIPPED
                     └─ user cancel ──────────► CANCELLED
PENDING / RETRYING ── user cancel ──► CANCELLED


| State | Meaning | Final? |
|---|---|---|
| `PENDING` | Waiting for dependencies | No |
| `READY` | Dependencies succeeded (in memory only, not saved) | No |
| `RUNNING` | A container may be running | No |
| `RETRYING` | Last attempt failed, waiting before the next | No |
| `SUCCESS` | Finished correctly | Yes |
| `FAILED` | Ran and failed (the real cause) | Yes |
| `SKIPPED` | Never ran because an upstream job failed | Yes |
| `CANCELLED` | Stopped or never started because the user cancelled | Yes |

**READY rule:** a job is READY when it is PENDING and every job in its `needs` is SUCCESS.

## 6. Scheduler design

- **Cycle detection and scheduling:** Kahn's algorithm, O(V + E).
- **Event-driven loop:** a new job starts as soon as a slot frees, not after a whole wave.
- **Single-writer rule:** only the scheduler thread changes state and writes to the database. Worker threads run a container and return a result, so no locks are needed on state.
- **Concurrency limit:** `max_concurrency` (default 4). Ready jobs without a free slot stay PENDING.
- **Failure rule:** when a job finally fails, all its descendants (transitive) become SKIPPED. Independent branches continue.
- **Retries** wait in the scheduler (`retry_at`), never inside a worker, so a waiting job holds no slot.

## 7. Interfaces (dependency direction)


Scheduler ──► Executor  (interface) ◄── DockerJobExecutor / FakeExecutor
Scheduler ──► Recorder  (interface) ◄── StateStore / NullRecorder
Recovery  ──► ContainerLookup (interface) ◄── DockerContainerLookup


The scheduler never imports Docker or sqlite3. Reasons: fast tests, swappable
parts, and pure logic that recovery can reuse.

## 8. Executor outcomes

| Situation | FailureKind | Job state | Retried by default? |
|---|---|---|---|
| Exit code 0 | `NONE` | SUCCESS | n/a |
| Non-zero exit | `EXIT_CODE` | FAILED | Yes, if retries enabled |
| Time limit exceeded | `TIMEOUT` | FAILED | Yes, if retries enabled |
| Memory limit exceeded | `OOM` | FAILED | No |
| Image not approved or Docker down | `STARTUP_ERROR` | FAILED | No |
| Executor crashed | `INTERNAL_ERROR` | FAILED | No |
| User cancelled | `CANCELLED` | CANCELLED | Never |
| Engine died during attempt, rerun | `INTERRUPTED` | (rerun) | n/a |
| Engine died, no evidence | `UNKNOWN_OUTCOME` | FAILED | No |

## 9. Container execution and resource limits

check image allowed → pull if missing → create (labels) → start
  → poll: exited? cancel? timeout? → SIGTERM → grace period → SIGKILL
  → read exit code + logs → (record result) → remove container

| Limit | Setting | Why |
|---|---|---|
| Memory | 128 MB, swap off | Stop memory hogs |
| CPU | 1 CPU | Stop CPU hogs |
| Processes | 128 | Stop fork bombs |
| Network | none | Jobs cannot reach the internet |
| Time | per-job `timeout` | Stop infinite loops |
| Images | allowlist plus `miniflow-` prefix | Do not run unknown images |
| Init process | `init=True` | Lets SIGTERM reach the job |

## 10. Data exchange between jobs

Jobs share one **workspace folder per run**, mounted at `/workspace`.


runs/
├── miniflow.db
├── <run-id-1>/workspace/   (orders.csv, validated.csv, report.txt ...)
└── <run-id-2>/workspace/   (a different run, never touched by the first)


| Rule | How it is enforced |
|---|---|
| Runs never overwrite each other | Unique run ID, folder creation fails if it exists |
| Jobs cannot choose host paths | No `volumes` field in YAML (`extra="forbid"`) |
| No Docker socket in jobs | Engine mounts only the workspace |

**Trade-off:** all jobs in a run can see all files in that run's workspace.

## 11. Persistence (SQLite)


runs  ──< job_executions  ──< job_attempts


| Table | One row per | Holds |
|---|---|---|
| `runs` | workflow run | ID, name, **YAML snapshot**, workspace, concurrency, status, heartbeat, cancel flag |
| `job_executions` | job in a run | Current state |
| `job_attempts` | try of a job | Status, exit code, failure kind, message, stdout, stderr, times |

**Which transitions are saved:**

| Transition | Saved? |
|---|---|
| created → PENDING | Yes |
| PENDING → READY | No (lasts microseconds) |
| READY → RUNNING | Yes, **before** the container starts |
| RUNNING → SUCCESS / FAILED | Yes, with skipped jobs, in **one transaction** |
| RUNNING → RETRYING | Yes |
| any → CANCELLED | Yes |

Settings: WAL mode (readers while writing), foreign keys on.

## 12. Cancellation chain

Ctrl+C or `miniflow cancel <run-id>` (sets a flag in SQLite)
  → watcher thread sees the flag → scheduler.cancel()
  → stop starting jobs; PENDING and RETRYING jobs → CANCELLED
  → executor.cancel_all() → each worker stops its container
      (SIGTERM → grace period → SIGKILL) → container removed
  → run status = CANCELLED


A job that finished before the cancel keeps its real result. A late cancel on a
finished run changes nothing.

| State | Reason |
|---|---|
| FAILED | The job ran and failed |
| SKIPPED | Upstream **failed** |
| CANCELLED | The **user** stopped it |

## 13. Crash recovery

**What survives a crash:** SQLite file, Docker containers, workspace files.
**What is lost:** scheduler memory, retry timers, threads.


                     miniflow recover
                            │
        1. FIND   runs with status RUNNING and a stale heartbeat
        2. CLAIM  atomic UPDATE (only one recoverer wins)
        3. LOAD   YAML snapshot → graph; job states from SQLite
        4. RECONCILE each job that was RUNNING against Docker labels
        5. RESUME Scheduler.restore() → run() continues


**Decision table (job was RUNNING when the engine died):**

| Docker has | Action |
|---|---|
| Container exited | **Adopt** exit code and logs. Do not rerun |
| Container running | Wait for it, then adopt |
| Container created, never started | Remove it and rerun (safe) |
| No container, job is `idempotent: true` | Rerun |
| No container, not idempotent | Mark FAILED (`UNKNOWN_OUTCOME`). A human checks |

Other states: terminal states are kept, PENDING continues normally, RETRYING
retries immediately (the backoff wait is lost).

**Key rule: record before, retain until recorded.**


1. save RUNNING → 2. run container → 3. save result → 4. remove container

The container is removed only after its result is in SQLite, so a crash between
steps 2 and 3 still leaves evidence.

**The crash window:**

engine:  RUNNING saved ─► container runs ─► result read ─✗ CRASH─► result saved ─► remove
SQLite:     RUNNING                         RUNNING (stale)         SUCCESS
Docker:     created      running            EXITED (retained)       removed
                                                 ▲
                                  recovery adopts this result

**Heartbeat:** the running engine updates `runs.heartbeat_at` every 2 s.
`recover` only claims runs whose heartbeat is older than `--stale-after`
(default 10 s), so it never takes over a live engine.

## 14. Invariants (true after any failure)

| # | Invariant |
|---|---|
| I1 | Every job ends SUCCESS, FAILED, SKIPPED or CANCELLED |
| I2 | A job is SUCCESS only if all its dependencies are SUCCESS |
| I3 | A SKIPPED job has at least one failed or skipped dependency |
| I4 | No side effect happens twice (unless idempotent and the outcome was unknown) |
| I5 | No attempt row is left open after a run ends |
| I6 | Run status is SUCCESS exactly when every job is SUCCESS |
| I7 | No container is left behind after a run ends |
| I8 | The engine never hangs forever |

## 15. Key design decisions

| # | Decision | Why | Cost |
|---|---|---|---|
| 1 | Scheduler knows nothing about Docker or SQLite | Testable, swappable | Adapter code |
| 2 | Kahn's algorithm | Same logic as scheduling, O(V+E) | No cycle path in errors |
| 3 | Threads, not asyncio | Work happens in Docker; threads only wait | Not general-purpose |
| 4 | Single-writer rule | No locks on state | Needs discipline |
| 5 | Shared workspace per run | Simplest for one trusted machine | No job isolation |
| 6 | SQLite, one transaction per change | Atomic, no server | One machine |
| 7 | Current state plus attempts, not event log | Enough for a static DAG | Cannot replay |
| 8 | Retries opt-in | Engine cannot tell transient from permanent | Authors must decide |
| 9 | Record before, retain until recorded | Keeps recovery evidence | Leftover containers if never recovered |
| 10 | Reconcile with Docker, not replay | Containers are inspectable | Only works for container jobs |
| 11 | Unknown outcome fails loudly unless idempotent | Beats double charging | Human follow-up |
| 12 | Fail-stop on database errors | A run with no record cannot be recovered | Run stays RUNNING until recovery |

## 16. Limitations

See `docs/limitations.md`. Main ones: retry waits are not durable, no fencing
token (a frozen engine can overwrite results), unknown outcomes need a human,
the shared workspace has no per-job isolation, stored logs are capped at 64 KB,
and everything runs on one machine.

## 17. Comparison with Temporal

See `docs/temporal-comparison.md`. MiniFlow reconciles current state with
Docker. Temporal replays an event history. Neither achieves exactly-once.