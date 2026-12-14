# MiniFlow: Known Limitations

## Overview

MiniFlow is a durable workflow engine that supports job execution, parallel scheduling, persistent state, retries, and crash recovery.

However, it still has limitations related to concurrency, recovery, persistence, isolation, and scalability.

Each limitation includes:
- **What happens:** The current system behavior.
- **Why it matters:** The impact on reliability or correctness.
- **Evidence:** Test or design observation that demonstrates the limitation.
- **Possible fix:** An approach to address the limitation.

---

## 1. Recovery and Concurrency Limitations

### L1. No Fencing (Split Brain)

- **What happens:** If an engine freezes longer than `--stale-after`, another engine can take over through `recover`. The old engine may wake up later and overwrite results. The job state and attempt row can then disagree.
- **Impact:** Incorrect final state and possible duplicate execution.
- **Evidence:** `test_s2_late_zombie_...` (xfail)
- **Possible fix:** Introduce a fencing token (owner epoch) and validate it on every database write. Reject writes from an outdated engine.

### L2. Heartbeat Uses Wall Clock

- **What happens:** Heartbeat timestamps use `time.time()`. A system clock jump can make a live run appear dead or a dead run appear alive.
- **Impact:** Recovery may take over too early or too late. The `--stale-after` threshold is only an estimate.
- **Evidence:** Documented, not tested.
- **Possible fix:** Use a database-managed lease with versioning or a monotonic time-based mechanism.

### L3. Retry Delays Are Not Durable

- **What happens:** Retry delays are stored in memory. After a crash, jobs in `RETRYING` state retry immediately instead of honoring the original backoff.
- **Impact:** Recovery ignores the intended retry delay and may cause unnecessary load.
- **Evidence:** Day 11 recovery tests.
- **Possible fix:** Persist a `retry_at` timestamp in SQLite and resume retries only when the scheduled time arrives.

---

## 2. Crash Recovery and Failure Handling

### L4. Missing Evidence Leads to Guesswork

- **What happens:** If a container disappears, MiniFlow reruns only jobs marked `idempotent: true`. Other jobs transition to `UNKNOWN_OUTCOME`.
- **Impact:** Manual investigation or follow-up is required to determine whether the operation actually completed.
- **Evidence:** `test_crash_at_every_database_write`
- **Possible fix:** Pass an idempotency key to jobs and introduce a command to manually resolve unknown outcomes.

### L5. Database Failure Causes Fail-Stop Behavior

- **What happens:** If a database operation fails, the engine raises an exception. Jobs already running may continue until they finish, but their results are not recorded until recovery.
- **Impact:** The workflow remains in `RUNNING` state, and completion information is delayed until recovery.
- **Evidence:** `test_recorder_failure_stops_...`
- **Possible fix:** Cancel running containers when database failures occur and introduce a retry loop for transient database errors.

### L6. Docker Daemon Failure or External Container Removal

- **What happens:** If the Docker daemon dies during execution or a container is manually removed, MiniFlow reports `STARTUP_ERROR`, losing the distinction between startup failure and lost execution evidence.
- **Impact:** Misleading failure classification and possible unknown execution outcome.
- **Evidence:** `test_container_removed_from_outside_...`
- **Possible fix:** Introduce a separate lost-container failure kind and treat missing execution evidence as `UNKNOWN_OUTCOME` when completion cannot be established.

### L10. Host Reboot During Execution

- **What happens:** A host reboot kills running containers in the middle of a job. Any partial external side effects may remain.
- **Impact:** MiniFlow cannot reliably determine whether the operation completed or partially executed.
- **Evidence:** Not testable in the current environment.
- **Possible fix:** Make jobs idempotent and use external systems that support operation-level deduplication or reconciliation.

---

## 3. Logging and Workspace Limitations

### L7. Logs Are Fully Read Into Memory

- **What happens:** Logs are read entirely into memory, while stored logs retain only the first 64 KB. The remaining output, which may contain the actual error, is lost.
- **Impact:** Increased memory usage and reduced debugging visibility.
- **Evidence:** `test_s1_...`, `test_5mb_of_output_...`
- **Possible fix:** Stream logs, retain both the beginning and end of output, and store complete logs as files in the workspace.

### L8. Shared Workspace Has No Ownership or Isolation

- **What happens:** Parallel jobs share the same workspace. Jobs can overwrite each other's files, and any job can read or delete files belonging to other jobs.
- **Impact:** Silent data loss and lack of isolation between jobs.
- **Evidence:** `test_s3_...`
- **Possible fix:** Introduce per-job output directories or adopt an artifact-based data exchange approach (Assignment 2, Option C).

---

## 4. Input Validation and Resource Limitations

### L9. No YAML Size Limit

- **What happens:** MiniFlow does not enforce a size limit on workflow YAML files. Large files or excessive alias expansion, such as a billion-laughs YAML payload, may consume significant memory.
- **Impact:** Potential denial of service during workflow validation.
- **Evidence:** Not tested.
- **Possible fix:** Reject files exceeding a configured size limit before parsing.

### L13. Resource Exhaustion Scenarios Not Tested

- **What happens:** Scenarios such as fork bombs, workspace disk exhaustion, CPU starvation, and image-pull hangs have not been tested.
- **Impact:** System behavior under these resource-exhaustion conditions is unknown.
- **Evidence:** No tests currently cover these scenarios.
- **Possible fix:** Add resource-exhaustion tests and enforce CPU, memory, disk, and execution-time limits.

---

## 5. Scalability and Operational Limitations

### L11. Single Machine and Single SQLite Writer

- **What happens:** MiniFlow runs on a single machine and relies on SQLite as its state store, with a single-writer design.
- **Impact:** Limited scalability and no distributed worker execution.
- **Evidence:** Architectural design limitation.
- **Possible fix:** Introduce a server-backed database and distributed workers coordinated through leases and ownership mechanisms.

### L12. Retained Containers Can Accumulate

- **What happens:** Containers remain available until their execution results are recorded. If a crashed workflow is never recovered, its containers may remain indefinitely.
- **Impact:** Unnecessary disk usage and resource accumulation.
- **Evidence:** `docker ps -a --filter label=miniflow.run`
- **Possible fix:** Introduce a `miniflow gc` command to identify and safely clean up abandoned containers.

---

## Summary

MiniFlow demonstrates the core concepts of durable workflow orchestration, but it is not yet a production-grade distributed workflow engine.

Its major limitations are:

1. **Concurrency safety:** No fencing mechanism to prevent stale engines from writing results.
2. **Durable scheduling:** Retry delays are not persisted across crashes.
3. **Recovery certainty:** Missing execution evidence can lead to unknown outcomes.
4. **Failure handling:** Database and Docker failures are not always classified or handled accurately.
5. **Job isolation:** Shared workspace files are not protected between parallel jobs.
6. **Scalability:** Single-machine execution and SQLite limit distributed operation.
7. **Operational safety:** Logging, cleanup, input limits, and resource-exhaustion handling need improvement.

These limitations identify the next engineering improvements required to move MiniFlow toward a more reliable workflow orchestration system.
