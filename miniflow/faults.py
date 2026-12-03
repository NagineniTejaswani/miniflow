import threading

from .executor import FailureKind, JobResult
from .models import Job, Workflow
from .retry import RetryPolicy


class FaultInjectingExecutor:
    """Makes chosen jobs fail their first N attempts, then runs them for real.
    Works with any workflow: it only knows job names, never what they do."""

    def __init__(self, inner, failures: dict[str, int]) -> None:
        self.inner = inner
        self.failures = failures            # job name -> number of attempts to fail
        self.calls: dict[str, int] = {}
        self._lock = threading.Lock()

    def run(self, job_id: str, job: Job | None) -> JobResult:
        with self._lock:
            n = self.calls.get(job_id, 0) + 1
            self.calls[job_id] = n
        if n <= self.failures.get(job_id, 0):
            return JobResult(False, exit_code=1, kind=FailureKind.EXIT_CODE,
                             message=f"injected failure (attempt {n})")
        return self.inner.run(job_id, job)


def with_retry(workflow: Workflow, **policy) -> Workflow:
    """Copy of the workflow with the same retry policy on every job."""
    jobs = {name: job.model_copy(update={"retry": RetryPolicy(**policy)})
            for name, job in workflow.jobs.items()}
    return workflow.model_copy(update={"jobs": jobs})