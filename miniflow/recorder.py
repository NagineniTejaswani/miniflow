from typing import Protocol

from .executor import JobResult
from .models import JobState


class Recorder(Protocol):
    """What the scheduler needs from a state store. Knows nothing about SQLite."""

    def job_started(self, job_id: str) -> None: ...

    def job_finished(self, job_id: str, state: JobState,
                     result: JobResult, skipped: list[str]) -> None: ...

    def run_finished(self, status: str) -> None: ...

    def attempt_failed(self, job_id: str, result: JobResult, delay: float) -> None: ...

    def jobs_cancelled(self, job_ids: list[str]) -> None: ...

class NullRecorder:
    """Default: records nothing."""

    def job_started(self, job_id: str) -> None:
        pass

    def job_finished(self, job_id: str, state: JobState,
                     result: JobResult, skipped: list[str]) -> None:
        pass

    def run_finished(self, status: str) -> None:
        pass

    def attempt_failed(self, job_id: str, result: JobResult, delay: float) -> None:
        pass

    def jobs_cancelled(self, job_ids: list[str]) -> None:          
        pass