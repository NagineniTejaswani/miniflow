import threading
import time

import docker
import pytest
from pydantic import ValidationError

from miniflow.executor import FailureKind, JobResult
from miniflow.models import Job, JobState
from miniflow.parser import load_workflow
from miniflow.retry import RetryPolicy, next_delay, should_retry
from miniflow.scheduler import Scheduler
from miniflow.storage import StateStore
from miniflow.workspace import create_run_workspace


def docker_available() -> bool:
    try:
        docker.from_env().ping()
        return True
    except Exception:
        return False


needs_docker = pytest.mark.skipif(not docker_available(), reason="Docker not running")

FAST = dict(max_attempts=3, delay=0.05, backoff=1)


def job(**retry) -> Job:
    return Job(image="alpine:3.20", command=["x"], retry=RetryPolicy(**retry))


class ScriptedExecutor:
    """Each job pops its next outcome from a script; empty script means success."""

    OUTCOMES = {
        "fail": (FailureKind.EXIT_CODE, 1),
        "timeout": (FailureKind.TIMEOUT, 137),
        "oom": (FailureKind.OOM, 137),
    }

    def __init__(self, script):
        self.script = {j: list(v) for j, v in script.items()}
        self.calls: list[tuple[str, float]] = []
        self._lock = threading.Lock()

    def run(self, job_id, job):
        with self._lock:
            self.calls.append((job_id, time.monotonic()))
            queue = self.script.get(job_id, [])
            outcome = queue.pop(0) if queue else "ok"
        if outcome == "ok":
            return JobResult(True, exit_code=0)
        kind, code = self.OUTCOMES[outcome]
        return JobResult(False, exit_code=code, kind=kind, message=outcome)

    def count(self, job_id):
        return sum(1 for j, _ in self.calls if j == job_id)

    def times(self, job_id):
        return [t for j, t in self.calls if j == job_id]


# ---------- policy logic (pure) ----------

def test_default_policy_means_no_retry():
    p = RetryPolicy()
    assert p.max_attempts == 1
    assert not should_retry(p, "EXIT_CODE", 1)


def test_backoff_doubles_each_attempt():
    p = RetryPolicy(delay=1, backoff=2, max_attempts=5)
    assert [next_delay(p, n) for n in (1, 2, 3, 4)] == [1, 2, 4, 8]


def test_delay_is_capped_by_max_delay():
    p = RetryPolicy(delay=1, backoff=10, max_delay=5, max_attempts=5)
    assert next_delay(p, 4) == 5


def test_jitter_stays_between_zero_and_computed_delay():
    p = RetryPolicy(delay=4, backoff=1, jitter=True)
    assert next_delay(p, 1, rng=lambda: 0.5) == 2.0
    assert next_delay(p, 1, rng=lambda: 0.0) == 0.0


def test_should_retry_stops_at_max_attempts():
    p = RetryPolicy(max_attempts=3)
    assert should_retry(p, "EXIT_CODE", 1)
    assert should_retry(p, "EXIT_CODE", 2)
    assert not should_retry(p, "EXIT_CODE", 3)


def test_permanent_kinds_not_retried_by_default():
    p = RetryPolicy(max_attempts=3)
    assert not should_retry(p, "OOM", 1)
    assert not should_retry(p, "STARTUP_ERROR", 1)


@pytest.mark.parametrize("bad", [
    {"max_attempts": 0},
    {"max_attempts": 99},
    {"backoff": 0.5},
    {"delay": -1},
    {"retry_on": ["NOPE"]},
    {"unknown_field": 1},
])
def test_invalid_policies_rejected(bad):
    with pytest.raises(ValidationError):
        RetryPolicy(**bad)


def test_retry_block_loads_from_yaml():
    wf = load_workflow("workflows/flaky-demo.yaml")
    assert wf.jobs["flaky"].retry.max_attempts == 4
    assert wf.jobs["prepare"].retry.max_attempts == 1


# ---------- scheduler behaviour ----------

def test_fails_twice_then_succeeds_on_third_attempt():
    ex = ScriptedExecutor({"a": ["fail", "fail"]})
    s = Scheduler({"a": []}, jobs={"a": job(**FAST)})
    s.run(ex)
    assert s.state["a"] == JobState.SUCCESS
    assert ex.count("a") == 3
    assert s.attempts["a"] == 3


def test_gives_up_after_max_attempts_and_skips_downstream():
    ex = ScriptedExecutor({"a": ["fail"] * 5})
    s = Scheduler({"a": [], "b": ["a"]}, jobs={"a": job(**FAST), "b": job()})
    s.run(ex)
    assert s.state["a"] == JobState.FAILED
    assert s.state["b"] == JobState.SKIPPED
    assert ex.count("a") == 3                      # bounded
    assert ex.count("b") == 0


def test_downstream_waits_for_final_outcome_not_first_failure():
    ex = ScriptedExecutor({"a": ["fail"]})
    s = Scheduler({"a": [], "b": ["a"]}, jobs={"a": job(**FAST), "b": job()})
    s.run(ex)
    assert s.state["b"] == JobState.SUCCESS        # not skipped by the first failure


def test_job_without_retry_policy_fails_immediately():
    ex = ScriptedExecutor({"a": ["fail"]})
    s = Scheduler({"a": []}, jobs={"a": job()})
    s.run(ex)
    assert s.state["a"] == JobState.FAILED and ex.count("a") == 1


def test_permanent_failure_kind_is_not_retried():
    ex = ScriptedExecutor({"a": ["oom"]})
    s = Scheduler({"a": []}, jobs={"a": job(**FAST)})
    s.run(ex)
    assert s.state["a"] == JobState.FAILED and ex.count("a") == 1


def test_retry_on_can_be_widened_to_include_oom():
    ex = ScriptedExecutor({"a": ["oom"]})
    s = Scheduler({"a": []}, jobs={"a": job(retry_on=["OOM"], **FAST)})
    s.run(ex)
    assert s.state["a"] == JobState.SUCCESS and ex.count("a") == 2


def test_backoff_wait_is_really_observed():
    ex = ScriptedExecutor({"a": ["fail"]})
    s = Scheduler({"a": []}, jobs={"a": job(max_attempts=2, delay=0.3, backoff=1)})
    s.run(ex)
    t = ex.times("a")
    assert t[1] - t[0] >= 0.25


def test_backoff_grows_between_attempts():
    ex = ScriptedExecutor({"a": ["fail", "fail"]})
    s = Scheduler({"a": []}, jobs={"a": job(max_attempts=3, delay=0.1, backoff=3)})
    s.run(ex)
    t = ex.times("a")
    assert (t[2] - t[1]) > (t[1] - t[0]) * 2       # ~0.3 vs ~0.1


def test_backing_off_job_does_not_hold_a_slot():
    """With one slot, an independent job runs while 'a' waits to retry."""
    ex = ScriptedExecutor({"a": ["fail"]})
    jobs = {"a": job(max_attempts=2, delay=0.5, backoff=1), "b": job()}
    s = Scheduler({"a": [], "b": []}, jobs=jobs, max_concurrency=1)
    s.run(ex)
    assert ex.times("b")[0] < ex.times("a")[1]
    assert s.state["a"] == s.state["b"] == JobState.SUCCESS


def test_retry_respects_concurrency_limit():
    ex = ScriptedExecutor({"a": ["fail"], "b": ["fail"], "c": ["fail"]})
    jobs = {n: job(max_attempts=2, delay=0.05, backoff=1) for n in "abc"}
    s = Scheduler({n: [] for n in "abc"}, jobs=jobs, max_concurrency=2)
    s.run(ex)
    assert s.peak_concurrency <= 2
    assert all(st == JobState.SUCCESS for st in s.state.values())


# ---------- persistence: each attempt separate ----------

def make_store(tmp_path, job_ids):
    store = StateStore(tmp_path / "miniflow.db")
    store.create_run("r1", "t", "name: t", str(tmp_path), job_ids, 4)
    return store


def test_each_attempt_is_a_separate_row(tmp_path):
    store = make_store(tmp_path, ["flaky"])
    ex = ScriptedExecutor({"flaky": ["fail", "fail"]})
    s = Scheduler({"flaky": []}, jobs={"flaky": job(**FAST)},
                  recorder=store.recorder("r1"))
    s.run(ex)
    rows = store.get_attempts("r1", "flaky")
    assert [r["attempt_no"] for r in rows] == [1, 2, 3]
    assert [r["status"] for r in rows] == ["FAILED", "FAILED", "SUCCESS"]
    assert all(r["finished_at"] for r in rows)
    assert rows[0]["exit_code"] == 1 and rows[2]["exit_code"] == 0
    assert store.get_jobs("r1")[0]["state"] == "SUCCESS"
    assert store.get_run("r1")["status"] == "SUCCESS"


def test_retrying_state_is_saved_between_attempts(tmp_path):
    store = make_store(tmp_path, ["a"])
    store.job_started("r1", "a")
    store.attempt_failed("r1", "a", JobResult(False, exit_code=1,
                         kind=FailureKind.EXIT_CODE, message="exit code 1"))
    assert store.get_jobs("r1")[0]["state"] == "RETRYING"
    attempt = store.get_attempts("r1", "a")[0]
    assert attempt["status"] == "FAILED" and attempt["finished_at"]
    # nothing is in flight: recovery would know the last attempt really ended
    assert [a for a in store.get_attempts("r1", "a") if a["finished_at"] is None] == []


def test_exhausted_retries_persist_failed_and_skipped(tmp_path):
    store = make_store(tmp_path, ["a", "b"])
    ex = ScriptedExecutor({"a": ["fail"] * 3})
    s = Scheduler({"a": [], "b": ["a"]}, jobs={"a": job(**FAST), "b": job()},
                  recorder=store.recorder("r1"))
    s.run(ex)
    states = {j["job_id"]: j["state"] for j in store.get_jobs("r1")}
    assert states == {"a": "FAILED", "b": "SKIPPED"}
    assert len(store.get_attempts("r1", "a")) == 3


# ---------- independent challenge: why payment retries are dangerous ----------

class PaymentProvider:
    """The charge succeeds, but the first reply is lost."""

    def __init__(self):
        self.charges: list[str] = []
        self._seen_keys: set[str] = set()

    def charge(self, order: str, key: str | None, lose_reply: bool) -> str:
        if key is None or key not in self._seen_keys:
            self.charges.append(order)               # money moves
            if key:
                self._seen_keys.add(key)
        if lose_reply:
            raise TimeoutError("no reply")
        return "paid"


def pay_with_retry(provider: PaymentProvider, key: str | None) -> None:
    for attempt in range(2):
        try:
            provider.charge("order-1001", key, lose_reply=(attempt == 0))
            return
        except TimeoutError:
            continue                                  # engine sees "failed", retries


def test_naive_retry_charges_customer_twice():
    p = PaymentProvider()
    pay_with_retry(p, key=None)
    assert p.charges == ["order-1001", "order-1001"]  # DOUBLE CHARGE


def test_idempotency_key_makes_retry_safe():
    p = PaymentProvider()
    pay_with_retry(p, key="order-1001")
    assert p.charges == ["order-1001"]                # charged once


# ---------- real Docker end to end ----------

def test_retry_block_loads_from_yaml(tmp_path):
    p = tmp_path / "wf.yaml"
    p.write_text("""
name: t
jobs:
  a:
    image: alpine:3.20
    command: ["echo"]
    retry: {max_attempts: 4, delay: 1, backoff: 2}
  b:
    needs: [a]
    image: alpine:3.20
    command: ["echo"]
""")
    wf = load_workflow(str(p))
    assert wf.jobs["a"].retry.max_attempts == 4
    assert wf.jobs["b"].retry.max_attempts == 1