from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Protocol

from .executor import FailureKind, JobResult, kind_for
from .models import JobState
from .parser import parse_workflow
from .scheduler import Scheduler


@dataclass
class ContainerInfo:
    container_id: str
    status: str                       # "created" | "running" | "exited"
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    oom_killed: bool = False
    timed_out: bool = False


class ContainerLookup(Protocol):
    """What recovery needs from Docker. Docker lives behind this interface."""
    def find_all(self, run_id: str) -> dict[str, ContainerInfo]: ...
    def wait(self, info: ContainerInfo, timeout: float) -> ContainerInfo: ...
    def remove(self, container_id: str) -> None: ...


class Decision(str, Enum):
    COMPLETED = "COMPLETED"            # finished while we were dead: adopt result
    STILL_RUNNING = "STILL_RUNNING"    # wait for it
    NEVER_STARTED = "NEVER_STARTED"    # created but never started: safe to rerun
    RERUN_UNKNOWN = "RERUN_UNKNOWN"    # no evidence, job is idempotent: rerun
    FAIL_UNKNOWN = "FAIL_UNKNOWN"      # no evidence, not idempotent: fail loudly


def classify(container: ContainerInfo | None, idempotent: bool) -> Decision:
    """The decision table for a job that was RUNNING when the engine died."""
    if container is None:
        return Decision.RERUN_UNKNOWN if idempotent else Decision.FAIL_UNKNOWN
    if container.status == "created":
        return Decision.NEVER_STARTED
    if container.status == "running":
        return Decision.STILL_RUNNING
    return Decision.COMPLETED


def result_from(c: ContainerInfo) -> JobResult:
    kind = kind_for(c.exit_code, c.oom_killed, c.timed_out)
    ok = kind == FailureKind.NONE
    return JobResult(
        success=ok, exit_code=c.exit_code, stdout=c.stdout, stderr=c.stderr,
        kind=kind, message="ok" if ok else f"{kind.value} (exit {c.exit_code})",
        container_id=c.container_id)


@dataclass
class RecoveryPlan:
    run_id: str
    states: dict[str, JobState]
    attempts: dict[str, int]
    finished: dict[str, JobResult] = field(default_factory=dict)
    rerun: set[str] = field(default_factory=set)
    leftovers: list[str] = field(default_factory=list)    # containers to delete
    notes: list[str] = field(default_factory=list)


def _remaining(store, run_id: str, job_id: str, timeout: int) -> float:
    open_ = [a for a in store.get_attempts(run_id, job_id) if a["finished_at"] is None]
    if not open_:
        return float(timeout)
    started = datetime.fromisoformat(open_[-1]["started_at"])
    elapsed = (datetime.now(timezone.utc) - started).total_seconds()
    return max(1.0, timeout - elapsed)


def reconcile(store, run_id: str, workflow, lookup: ContainerLookup,
              log=print) -> RecoveryPlan:
    rows = store.get_jobs(run_id)
    plan = RecoveryPlan(
        run_id,
        states={r["job_id"]: JobState(r["state"]) for r in rows},
        attempts={r["job_id"]: r["attempts"] for r in rows})
    containers = lookup.find_all(run_id)

    for job_id, state in plan.states.items():
        c = containers.get(job_id)

        if state != JobState.RUNNING:
            if c:                                   # nothing needs this evidence any more
                plan.leftovers.append(c.container_id)
            continue

        definition = workflow.jobs[job_id]
        decision = classify(c, definition.idempotent)
        plan.notes.append(f"{job_id}: was RUNNING -> {decision.value}")

        if decision == Decision.COMPLETED:
            plan.finished[job_id] = result_from(c)
        elif decision == Decision.STILL_RUNNING:
            log(f"  {job_id}: container still running, waiting for it...")
            done = lookup.wait(c, _remaining(store, run_id, job_id, definition.timeout))
            plan.finished[job_id] = result_from(done)
        elif decision == Decision.NEVER_STARTED:
            plan.leftovers.append(c.container_id)
            plan.rerun.add(job_id)
        elif decision == Decision.RERUN_UNKNOWN:
            plan.rerun.add(job_id)
        else:
            plan.finished[job_id] = JobResult(
                False, kind=FailureKind.UNKNOWN_OUTCOME,
                message="outcome unknown after crash and job is not idempotent; "
                        "not rerun. Check its side effects manually.")
    for note in plan.notes:
        log(f"  {note}")
    return plan


def prepare_recovery(store, run_id: str, lookup: ContainerLookup,
                     stale_after: float = 10.0, log=print):
    """Returns (scheduler, plan) ready for scheduler.run(executor),
    or None if the run is not orphaned (engine alive, finished, or claimed by someone else)."""
    if not store.claim_run(run_id, stale_after):
        return None
    run = store.get_run(run_id)
    workflow = parse_workflow(run["workflow_yaml"])      # the snapshot, not the file on disk
    plan = reconcile(store, run_id, workflow, lookup, log)
    for container_id in plan.leftovers:
        lookup.remove(container_id)

    scheduler = Scheduler.from_workflow(
        workflow, max_concurrency=run["max_concurrency"],
        recorder=store.recorder(run_id))
    scheduler.restore(plan.states, plan.attempts, plan.finished, plan.rerun)
    if store.is_cancel_requested(run_id):
        log("  cancel was requested before the crash: finishing the cancellation")
        scheduler.cancel()
    return scheduler, plan