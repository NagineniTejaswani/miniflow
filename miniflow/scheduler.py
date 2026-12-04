import time
from collections import deque
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait

from .executor import Executor, FailureKind, JobResult
from .models import Job, JobState, Workflow
from .timeline import JobTiming
from .recorder import NullRecorder, Recorder
from .retry import next_delay, should_retry
import threading

TERMINAL = {JobState.SUCCESS, JobState.FAILED, JobState.SKIPPED, JobState.CANCELLED}
CANCEL_POLL = 0.2      # how often the loop looks up while jobs are running

def find_cycle_jobs(graph: dict[str, list[str]]) -> list[str]:
    """Kahn's algorithm. graph maps job -> jobs it needs.
    Returns jobs that could never run (in or behind a cycle). Empty list = no cycle.
    Time: O(V + E)."""
    waiting = {job: len(needs) for job, needs in graph.items()}
    dependents = {job: [] for job in graph}          # who is waiting on me?
    for job, needs in graph.items():
        for dep in needs:
            dependents[dep].append(job)

    queue = deque(job for job, n in waiting.items() if n == 0)
    while queue:
        job = queue.popleft()
        for child in dependents[job]:
            waiting[child] -= 1
            if waiting[child] == 0:
                queue.append(child)

    return [job for job, n in waiting.items() if n > 0]

class Scheduler:
    """Decides what runs when. Knows nothing about Docker.

    Thread rule: only the thread that calls run() ever changes
    self.state / self.results / self.timeline. Workers just execute and return.
    """

    def __init__(self, graph: dict[str, list[str]],
                 jobs: dict[str, Job] | None = None,
                 max_concurrency: int = 4, recorder: Recorder | None = None) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be at least 1")
        self.graph = graph
        self.jobs = jobs or {}
        self.max_concurrency = max_concurrency
        self.state = {job: JobState.PENDING for job in graph}
        self.results: dict[str, JobResult] = {}
        self.timeline: dict[str, JobTiming] = {}
        self.peak_concurrency = 0
        self.recorder = recorder or NullRecorder()
        self.attempts: dict[str, int] = {}
        self.dependents: dict[str, list[str]] = {job: [] for job in graph}
        self.cancel_event = threading.Event()
        self.recovered: dict[str, JobResult] = {}   # results found in containers
        self.rerun: set[str] = set()                # jobs to run again after a crash
        for job, needs in graph.items():
            for dep in needs:
                self.dependents[dep].append(job)

    @classmethod
    def from_workflow(cls, workflow: Workflow, max_concurrency: int = 4, recorder: Recorder | None = None) -> "Scheduler":
        graph = {name: job.needs for name, job in workflow.jobs.items()}
        return cls(graph, jobs=workflow.jobs, max_concurrency=max_concurrency,recorder=recorder)

    def ready_jobs(self) -> list[str]:
        return [
            job for job, state in self.state.items()
            if state == JobState.PENDING
            and all(self.state[dep] == JobState.SUCCESS for dep in self.graph[job])
        ]

    def mark_success(self, job: str) -> None:
        self.state[job] = JobState.SUCCESS

    def mark_failed(self, job: str) -> list[str]:
        self.state[job] = JobState.FAILED
        return self._skip_downstream(job)

    def _skip_downstream(self, failed: str) -> list[str]:
        skipped: list[str] = []
        stack = list(self.dependents[failed])
        while stack:
            job = stack.pop()
            if self.state[job] == JobState.PENDING:
                self.state[job] = JobState.SKIPPED
                skipped.append(job)
                stack.extend(self.dependents[job])
        return skipped
    
    def _overall_status(self) -> str:
        states = set(self.state.values())
        if states == {JobState.SUCCESS}:
            return "SUCCESS"              # a late cancel changes nothing
        if JobState.CANCELLED in states:
            return "CANCELLED"
        return "FAILED"

    def is_finished(self) -> bool:
        return all(state in TERMINAL for state in self.state.values())

    def _execute(self, executor: Executor, job: str) -> JobResult:
        try:
            return executor.run(job, self.jobs.get(job))
        except Exception as e:   # safety net: one bad job must not crash the engine
            return JobResult(False, kind=FailureKind.INTERNAL_ERROR,
                             message=f"executor crashed: {e}")

    def _timed_execute(self, executor: Executor, job: str,
                       t0: float) -> tuple[JobResult, JobTiming]:
        """Runs in a WORKER thread. Touches no scheduler state."""
        start = time.monotonic() - t0
        result = self._execute(executor, job)
        end = time.monotonic() - t0
        return result, JobTiming(start, end)

    def _submit(self, pool, executor, job: str, t0: float, running: dict) -> None:
        """Start one attempt of a job. Record RUNNING BEFORE the container starts."""
        self.state[job] = JobState.RUNNING
        self.attempts[job] = self.attempts.get(job, 0) + 1
        self.recorder.job_started(job)
        running[pool.submit(self._timed_execute, executor, job, t0)] = job

    def _retry_delay(self, job: str, result: JobResult) -> float | None:
        """Seconds to wait before retrying, or None if the job should fail now."""
        definition = self.jobs.get(job)
        if definition is None:
            return None
        policy = definition.retry
        attempt_no = self.attempts[job]
        if should_retry(policy, result.kind.value, attempt_no):
            return next_delay(policy, attempt_no)
        return None

    def cancel(self) -> None:
        """Request cancellation. Thread-safe: it only sets a flag.
        The scheduler loop does the actual work."""
        self.cancel_event.set()

    def _begin_cancel(self, executor: Executor, retry_at: dict) -> None:
        """Runs once. Cancels everything that is not currently running."""
        retry_at.clear()                                  # no more retries
        waiting = [j for j, s in self.state.items()
                   if s in (JobState.PENDING, JobState.RETRYING)]
        for j in waiting:
            self.state[j] = JobState.CANCELLED
        self.recorder.jobs_cancelled(waiting)             # save intent first
        stop = getattr(executor, "cancel_all", None)      # propagate to containers
        if stop:
            stop()

    def restore(self, states: dict[str, JobState], attempts: dict[str, int],
                finished: dict[str, JobResult] | None = None,
                rerun: set[str] | None = None) -> None:
        """Load state rebuilt by recovery. Call before run()."""
        self.state.update(states)
        self.attempts.update(attempts)
        self.recovered = dict(finished or {})
        self.rerun = set(rerun or ())

    def _release(self, executor: Executor, job: str) -> None:
        """Result is saved, so the container is no longer needed as evidence."""
        release = getattr(executor, "release", None)
        result = self.results.get(job)
        if release and result and result.container_id:
            try:
                release(result.container_id)
            except Exception:
                pass          # a leftover container is harmless; recovery sweeps it

    def _apply_result(self, job: str, result: JobResult, cancelling: bool,
                      retry_at: dict[str, float]) -> None:
        """Decide what one finished attempt means. Scheduler thread only."""
        if result.success:                              # a real result always wins
            self.mark_success(job)
            self.recorder.job_finished(job, JobState.SUCCESS, result, [])
            return
        if cancelling:                                  # never retry while cancelling
            if result.kind == FailureKind.CANCELLED:
                self.state[job] = JobState.CANCELLED
                self.recorder.job_finished(job, JobState.CANCELLED, result, [])
            else:
                skipped = self.mark_failed(job)
                self.recorder.job_finished(job, JobState.FAILED, result, skipped)
            return
        delay = self._retry_delay(job, result)
        if delay is not None:
            self.state[job] = JobState.RETRYING
            retry_at[job] = time.monotonic() + delay
            self.recorder.attempt_failed(job, result, delay)
            return
        skipped = self.mark_failed(job)
        self.recorder.job_finished(job, JobState.FAILED, result, skipped)

    def _resume(self, executor: Executor, retry_at: dict[str, float]) -> None:
        """After restore(): replay what recovery found. Does nothing on a normal run."""
        now = time.monotonic()
        for job, state in self.state.items():
            if state == JobState.RETRYING:
                retry_at[job] = now                     # its wait was lost: retry now
        interrupted = JobResult(
            False, kind=FailureKind.INTERRUPTED,
            message="engine crashed during this attempt; running it again")
        for job in sorted(self.rerun):
            self.state[job] = JobState.RETRYING
            retry_at[job] = now
            self.recorder.attempt_failed(job, interrupted, 0.0)   # closes the open attempt
        for job, result in self.recovered.items():
            self.results[job] = result
            self._apply_result(job, result, False, retry_at)
            self._release(executor, job)

    def run(self, executor: Executor) -> None:
        t0 = time.monotonic()
        running: dict[Future, str] = {}
        retry_at: dict[str, float] = {}
        cancelling = False
        self._resume(executor, retry_at)

        with ThreadPoolExecutor(max_workers=self.max_concurrency) as pool:
            while True:
                # 0. Cancellation requested? (finished jobs from the last pass are
                #    already recorded, so a job that finished first keeps its result)
                if self.cancel_event.is_set() and not cancelling:
                    cancelling = True
                    self._begin_cancel(executor, retry_at)

                if not cancelling:
                    # 1a. Retries that are due
                    now = time.monotonic()
                    due = sorted((at, j) for j, at in retry_at.items() if at <= now)
                    for _, job in due:
                        if len(running) >= self.max_concurrency:
                            break
                        del retry_at[job]
                        self._submit(pool, executor, job, t0, running)

                    # 1b. Newly ready jobs
                    for job in self.ready_jobs():
                        if len(running) >= self.max_concurrency:
                            break
                        self.state[job] = JobState.READY
                        self._submit(pool, executor, job, t0, running)
                    self.peak_concurrency = max(self.peak_concurrency, len(running))

                # 2. Nothing running, nothing waiting: done, or stuck
                if not running and not retry_at:
                    if self.is_finished():
                        self.recorder.run_finished(self._overall_status())
                        return
                    raise RuntimeError(
                        "Scheduler stuck: no ready jobs but workflow unfinished")

                # 3. Wait, but wake often enough to notice a cancel request
                done = set()
                if running:
                    timeout = CANCEL_POLL
                    if retry_at and len(running) < self.max_concurrency:
                        timeout = min(timeout,
                                      max(0.0, min(retry_at.values()) - time.monotonic()))
                    done, _ = wait(running, timeout=timeout, return_when=FIRST_COMPLETED)
                else:
                    # only retries pending: sleep until due, or until cancelled
                    self.cancel_event.wait(
                        max(0.0, min(retry_at.values()) - time.monotonic()))

                # 4. Handle finished attempts (scheduler thread only)
                for fut in done:
                    job = running.pop(fut)
                    result, timing = fut.result()
                    self.results[job] = result
                    first = self.timeline.get(job)
                    self.timeline[job] = (JobTiming(first.start, timing.end)
                                          if first else timing)
                    self._apply_result(job, result, cancelling, retry_at)
                    self._release(executor, job)      # AFTER the result is recorded

                    if result.success:                      # a real result always wins
                        self.mark_success(job)
                        self.recorder.job_finished(job, JobState.SUCCESS, result, [])
                        continue

                    if cancelling:                          # never retry while cancelling
                        if result.kind == FailureKind.CANCELLED:
                            self.state[job] = JobState.CANCELLED
                            self.recorder.job_finished(job, JobState.CANCELLED, result, [])
                        else:
                            skipped = self.mark_failed(job)
                            self.recorder.job_finished(job, JobState.FAILED, result, skipped)
                        continue

                    delay = self._retry_delay(job, result)
                    if delay is not None:
                        self.state[job] = JobState.RETRYING
                        retry_at[job] = time.monotonic() + delay
                        self.recorder.attempt_failed(job, result, delay)
                        continue

                    skipped = self.mark_failed(job)
                    self.recorder.job_finished(job, JobState.FAILED, result, skipped)