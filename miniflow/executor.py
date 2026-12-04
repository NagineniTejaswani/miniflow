from dataclasses import dataclass
from enum import Enum
from typing import Protocol
import threading
from .models import Job


class FailureKind(str, Enum):
    NONE = "NONE"
    EXIT_CODE = "EXIT_CODE"
    TIMEOUT = "TIMEOUT"
    OOM = "OOM"
    STARTUP_ERROR = "STARTUP_ERROR"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    CANCELLED = "CANCELLED"
    INTERRUPTED = "INTERRUPTED"          # engine died during the attempt; it will be rerun
    UNKNOWN_OUTCOME = "UNKNOWN_OUTCOME"  # engine died; no evidence; not safe to rerun


@dataclass
class JobResult:
    success: bool
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    kind: FailureKind = FailureKind.NONE
    message: str = "ok"
    container_id: str | None = None


class Executor(Protocol):
    """The contract. Scheduler depends on this, never on Docker."""

    def run(self, job_id: str, job: Job | None) -> JobResult: ...

class FakeExecutor:
    def __init__(self, fail: set[str] | None = None) -> None:
        self.fail = fail or set()
        self.executed: list[str] = []
        self.jobs_seen: dict[str, Job | None] = {}
        self._lock = threading.Lock()

    def run(self, job_id: str, job: Job | None = None) -> JobResult:
        with self._lock:
            self.executed.append(job_id)
            self.jobs_seen[job_id] = job
        if job_id in self.fail:
            return JobResult(False, exit_code=1, kind=FailureKind.EXIT_CODE,
                             message="exit code 1")
        return JobResult(True, exit_code=0)

def kind_for(exit_code: int | None, oom_killed: bool = False,
             timed_out: bool = False, cancelled: bool = False) -> FailureKind:
    if timed_out:
        return FailureKind.TIMEOUT
    if cancelled:
        return FailureKind.CANCELLED
    if oom_killed:
        return FailureKind.OOM
    if exit_code != 0:
        return FailureKind.EXIT_CODE
    return FailureKind.NONE