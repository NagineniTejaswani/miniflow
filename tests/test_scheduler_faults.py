import random
import threading
import time
from collections import Counter

import pytest

from miniflow.executor import FailureKind, FakeExecutor, JobResult
from miniflow.models import Job, JobState
from miniflow.retry import RetryPolicy
from miniflow.scheduler import Scheduler
from miniflow.storage import StateStore

S = JobState

# ---------- dependency failures, in different graph shapes ----------

SHAPES = {
    # name: (graph, job that fails, expected SKIPPED, expected SUCCESS)
    "chain":   ({"a": [], "b": ["a"], "c": ["b"], "d": ["c"]}, "b", {"c", "d"}, {"a"}),
    "diamond": ({"a": [], "b": ["a"], "c": ["a"], "d": ["b", "c"]}, "b", {"d"}, {"a", "c"}),
    "fan-out": ({"a": [], "b": ["a"], "c": ["a"], "d": ["a"]}, "a", {"b", "c", "d"}, set()),
    "fan-in":  ({"a": [], "b": [], "c": [], "d": ["a", "b", "c"]}, "b", {"d"}, {"a", "c"}),
}


@pytest.mark.parametrize("shape", list(SHAPES))
def test_failure_skips_exactly_the_descendants(shape):
    graph, failing, skipped, ok = SHAPES[shape]
    ex = FakeExecutor(fail={failing})
    s = Scheduler(graph, max_concurrency=2)
    s.run(ex)
    assert s.state[failing] == S.FAILED
    assert {j for j, st in s.state.items() if st == S.SKIPPED} == skipped
    assert {j for j, st in s.state.items() if st == S.SUCCESS} == ok
    assert not (set(ex.executed) & skipped)          # skipped jobs never started


def test_two_failed_parents_skip_the_child_once():
    s = Scheduler({"a": [], "b": [], "c": ["a", "b"]}, max_concurrency=2)
    ex = FakeExecutor(fail={"a", "b"})
    s.run(ex)
    assert s.state["c"] == S.SKIPPED
    assert sorted(ex.executed) == ["a", "b"]


def test_deep_chain_failure_does_not_recurse_or_run_anything_else():
    n = 500
    graph = {f"j{i}": ([f"j{i-1}"] if i else []) for i in range(n)}
    ex = FakeExecutor(fail={"j0"})
    s = Scheduler(graph)
    s.run(ex)
    assert ex.executed == ["j0"]
    assert sum(1 for st in s.state.values() if st == S.SKIPPED) == n - 1


class Tracking:
    def __init__(self, delay=0.01):
        self.delay, self.active, self.peak = delay, 0, 0
        self._lock = threading.Lock()

    def run(self, job_id, job):
        with self._lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
        time.sleep(self.delay)
        with self._lock:
            self.active -= 1
        return JobResult(True, exit_code=0)


def test_wide_fan_out_respects_the_concurrency_limit():
    graph = {"root": []}
    graph.update({f"c{i}": ["root"] for i in range(100)})
    ex = Tracking()
    s = Scheduler(graph, max_concurrency=4)
    s.run(ex)
    assert ex.peak <= 4
    assert all(st == S.SUCCESS for st in s.state.values())


# ---------- property test: random workflows, random failures ----------

def random_dag(rng, n):
    names = [f"j{i}" for i in range(n)]
    return {name: rng.sample(names[:i], rng.randint(0, min(i, 3)))
            for i, name in enumerate(names)}


@pytest.mark.parametrize("seed", range(60))
def test_random_workflows_keep_the_invariants(seed):
    rng = random.Random(seed)
    graph = random_dag(rng, rng.randint(1, 25))
    fail = {n for n in graph if rng.random() < 0.2}
    ex = FakeExecutor(fail=fail)
    s = Scheduler(graph, max_concurrency=rng.randint(1, 4))
    s.run(ex)

    assert s.is_finished()                                    # I1
    assert len(ex.executed) == len(set(ex.executed))          # nothing ran twice
    for name, needs in graph.items():
        deps = [s.state[d] for d in needs]
        if s.state[name] == S.SUCCESS:                        # I2
            assert all(d == S.SUCCESS for d in deps) and name not in fail
        elif s.state[name] == S.SKIPPED:                      # I3
            assert any(d in (S.FAILED, S.SKIPPED) for d in deps)
            assert name not in ex.executed
        else:
            assert s.state[name] == S.FAILED and name in fail
            assert all(d == S.SUCCESS for d in deps)
        if name in s.timeline:                                # order respected
            for d in needs:
                assert s.timeline[d].end <= s.timeline[name].start


# ---------- retry exhaustion ----------

class Scripted:
    """Per-job list of outcomes: 'fail' or 'oom'. Empty list means success."""

    def __init__(self, script):
        self.script = {k: list(v) for k, v in script.items()}
        self.calls = Counter()
        self._lock = threading.Lock()

    def run(self, job_id, job):
        with self._lock:
            self.calls[job_id] += 1
            q = self.script.get(job_id, [])
            outcome = q.pop(0) if q else "ok"
        if outcome == "ok":
            return JobResult(True, exit_code=0)
        kind = FailureKind.OOM if outcome == "oom" else FailureKind.EXIT_CODE
        return JobResult(False, exit_code=137 if outcome == "oom" else 1,
                         kind=kind, message=outcome)


def job(**retry):
    return Job(image="alpine:3.20", command=["x"], retry=RetryPolicy(**retry))


def test_many_jobs_exhaust_retries_within_the_concurrency_limit(tmp_path):
    names = [f"j{i}" for i in range(10)]
    store = StateStore(tmp_path / "miniflow.db")
    store.create_run("r1", "t", "name: t", str(tmp_path), names, 3)
    jobs = {n: job(max_attempts=3, delay=0.01, backoff=1) for n in names}
    ex = Scripted({n: ["fail"] * 10 for n in names})
    s = Scheduler({n: [] for n in names}, jobs=jobs, max_concurrency=3,
                  recorder=store.recorder("r1"))
    s.run(ex)

    assert s.peak_concurrency <= 3
    for n in names:
        assert s.state[n] == S.FAILED and ex.calls[n] == 3        # bounded
        rows = store.get_attempts("r1", n)
        assert [r["status"] for r in rows] == ["FAILED"] * 3      # every attempt recorded
        assert all(r["finished_at"] for r in rows)                # I5
    assert store.get_run("r1")["status"] == "FAILED"


def test_downstream_of_an_exhausted_job_is_never_attempted():
    jobs = {"a": job(max_attempts=2, delay=0.01, backoff=1),
            "b": job(max_attempts=5, delay=0.01, backoff=1)}
    ex = Scripted({"a": ["fail"] * 5})
    s = Scheduler({"a": [], "b": ["a"]}, jobs=jobs)
    s.run(ex)
    assert s.state["b"] == S.SKIPPED and ex.calls["b"] == 0


def test_retrying_stops_at_the_first_non_retryable_failure():
    ex = Scripted({"a": ["fail", "oom"]})          # EXIT_CODE is retryable, OOM is not
    s = Scheduler({"a": []}, jobs={"a": job(max_attempts=5, delay=0.01, backoff=1)})
    s.run(ex)
    assert s.state["a"] == S.FAILED and ex.calls["a"] == 2


def test_total_retry_time_is_bounded_by_the_policy():
    s = Scheduler({"a": []}, jobs={"a": job(max_attempts=4, delay=0.05, backoff=2)})
    t = time.monotonic()
    s.run(Scripted({"a": ["fail"] * 9}))            # waits 0.05 + 0.1 + 0.2
    assert 0.3 <= time.monotonic() - t < 3