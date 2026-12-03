import sqlite3
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import docker
import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from miniflow.cancel import watch_for_cancel
from miniflow.cli import app
from miniflow.docker_executor import DockerExecutor, DockerJobExecutor
from miniflow.executor import FailureKind, JobResult
from miniflow.models import Job, JobState
from miniflow.parser import load_workflow
from miniflow.retry import RetryPolicy
from miniflow.scheduler import Scheduler
from miniflow.storage import StateStore


def docker_available() -> bool:
    try:
        docker.from_env().ping()
        return True
    except Exception:
        return False


needs_docker = pytest.mark.skipif(not docker_available(), reason="Docker not running")


def leftovers() -> set[str]:
    c = docker.from_env()
    return {x.id for x in c.containers.list(all=True, filters={"label": "miniflow=1"})}


# ---------- fakes ----------

class CancellableExecutor:
    """Sleeps in slices and obeys cancel_all(), like the Docker executor."""

    def __init__(self, delays=None, default=0.05):
        self.delays = delays or {}
        self.default = default
        self.calls: list[str] = []
        self._event = threading.Event()
        self._lock = threading.Lock()

    def cancel_all(self):
        self._event.set()

    def run(self, job_id, job):
        with self._lock:
            self.calls.append(job_id)
        if self._event.wait(self.delays.get(job_id, self.default)):
            return JobResult(False, exit_code=143, kind=FailureKind.CANCELLED,
                             message="cancelled")
        return JobResult(True, exit_code=0)


class FinishesThenCancels:
    """Job 'a' succeeds at the very moment the user cancels."""

    def __init__(self, scheduler):
        self.scheduler = scheduler
        self.calls: list[str] = []

    def run(self, job_id, job):
        self.calls.append(job_id)
        if job_id == "a":
            self.scheduler.cancel()
        return JobResult(True, exit_code=0)

    def cancel_all(self):
        pass


class AlwaysFails:
    def __init__(self):
        self.calls = 0

    def run(self, job_id, job):
        self.calls += 1
        return JobResult(False, exit_code=1, kind=FailureKind.EXIT_CODE, message="boom")


def cancel_later(s, seconds=0.3):
    threading.Timer(seconds, s.cancel).start()


# ---------- scheduler cancellation (no Docker) ----------

def test_cancel_stops_running_job_and_cancels_the_rest():
    s = Scheduler({"a": [], "b": ["a"], "c": ["b"]})
    ex = CancellableExecutor(delays={"a": 10})
    cancel_later(s)
    t = time.monotonic()
    s.run(ex)
    assert time.monotonic() - t < 3                      # did not wait 10 s
    assert set(s.state.values()) == {JobState.CANCELLED}
    assert ex.calls == ["a"]                              # b and c never started


def test_cancel_before_anything_starts():
    s = Scheduler({"a": [], "b": ["a"]})
    ex = CancellableExecutor()
    s.cancel()
    s.run(ex)
    assert ex.calls == []
    assert set(s.state.values()) == {JobState.CANCELLED}


def test_all_parallel_running_jobs_are_cancelled():
    s = Scheduler({"a": [], "b": []}, max_concurrency=2)
    cancel_later(s)
    s.run(CancellableExecutor(delays={"a": 10, "b": 10}))
    assert s.state["a"] == s.state["b"] == JobState.CANCELLED


def test_job_waiting_to_retry_is_cancelled_not_retried():
    job = Job(image="alpine:3.20", command=["x"],
              retry=RetryPolicy(max_attempts=3, delay=10, backoff=1))
    ex = AlwaysFails()
    s = Scheduler({"a": []}, jobs={"a": job})
    cancel_later(s)
    t = time.monotonic()
    s.run(ex)
    assert time.monotonic() - t < 3                      # did not sleep 10 s
    assert s.state["a"] == JobState.CANCELLED
    assert ex.calls == 1                                  # no retry


# ---------- the race: cancel arrives as a job finishes ----------

def test_job_that_finished_keeps_its_result_and_dependents_do_not_start():
    s = Scheduler({"a": [], "b": ["a"]})
    ex = FinishesThenCancels(s)
    s.run(ex)
    assert s.state["a"] == JobState.SUCCESS               # fact beats request
    assert s.state["b"] == JobState.CANCELLED
    assert ex.calls == ["a"]


def test_late_cancel_on_the_last_job_leaves_run_successful(tmp_path):
    store = StateStore(tmp_path / "miniflow.db")
    store.create_run("r1", "t", "name: t", str(tmp_path), ["a"], 1)
    s = Scheduler({"a": []}, recorder=store.recorder("r1"))
    s.run(FinishesThenCancels(s))
    assert s.state["a"] == JobState.SUCCESS
    assert store.get_run("r1")["status"] == "SUCCESS"     # cancel was too late


# ---------- persistence ----------

def test_cancellation_is_persisted(tmp_path):
    store = StateStore(tmp_path / "miniflow.db")
    store.create_run("r1", "t", "name: t", str(tmp_path), ["a", "b"], 4)
    s = Scheduler({"a": [], "b": ["a"]}, recorder=store.recorder("r1"))
    cancel_later(s)
    s.run(CancellableExecutor(delays={"a": 10}))
    states = {j["job_id"]: j["state"] for j in store.get_jobs("r1")}
    assert states == {"a": "CANCELLED", "b": "CANCELLED"}
    assert store.get_run("r1")["status"] == "CANCELLED"
    assert store.get_attempts("r1", "a")[0]["status"] == "CANCELLED"


# ---------- cancel request across processes ----------

def test_request_cancel_only_works_on_a_running_run(tmp_path):
    store = StateStore(tmp_path / "miniflow.db")
    store.create_run("r1", "t", "name: t", str(tmp_path), ["a"], 1)
    assert store.request_cancel("r1") is True
    assert store.is_cancel_requested("r1")
    store.run_finished("r1", "SUCCESS")
    store.create_run("r2", "t", "name: t", str(tmp_path), ["a"], 1)
    store.run_finished("r2", "SUCCESS")
    assert store.request_cancel("r2") is False            # too late
    assert not store.is_cancel_requested("r2")
    assert store.request_cancel("ghost") is False


def test_watcher_turns_a_database_flag_into_cancellation(tmp_path):
    db = tmp_path / "miniflow.db"
    store = StateStore(db)
    store.create_run("r1", "t", "name: t", str(tmp_path), ["a"], 1)
    s = Scheduler({"a": []}, recorder=store.recorder("r1"))
    stop = threading.Event()
    watch_for_cancel(db, "r1", s, stop, interval=0.05)
    # another "process" (own connection) asks for cancellation
    threading.Timer(0.3, lambda: StateStore(db).request_cancel("r1")).start()
    t = time.monotonic()
    s.run(CancellableExecutor(delays={"a": 10}))
    stop.set()
    assert time.monotonic() - t < 4
    assert s.state["a"] == JobState.CANCELLED


def test_old_database_gets_the_cancel_column(tmp_path):
    db = tmp_path / "old.db"
    c = sqlite3.connect(db)
    c.executescript(
        "CREATE TABLE runs (run_id TEXT PRIMARY KEY, workflow_name TEXT NOT NULL,"
        " workflow_yaml TEXT NOT NULL, workspace TEXT NOT NULL,"
        " max_concurrency INTEGER NOT NULL, status TEXT NOT NULL,"
        " created_at TEXT NOT NULL, finished_at TEXT);")
    c.close()
    store = StateStore(db)
    cols = {r["name"] for r in store.conn.execute("PRAGMA table_info(runs)")}
    assert "cancel_requested" in cols


def test_cancel_command_flags_a_running_run(tmp_path):
    store = StateStore(tmp_path / "miniflow.db")
    store.create_run("r1", "t", "name: t", str(tmp_path), ["a"], 1)
    res = CliRunner().invoke(app, ["cancel", "r1", "--runs-dir", str(tmp_path)])
    assert res.exit_code == 0
    assert store.is_cancel_requested("r1")


def test_cancel_command_on_finished_run_says_too_late(tmp_path):
    store = StateStore(tmp_path / "miniflow.db")
    store.create_run("r1", "t", "name: t", str(tmp_path), ["a"], 1)
    store.run_finished("r1", "SUCCESS")
    res = CliRunner().invoke(app, ["cancel", "r1", "--runs-dir", str(tmp_path)])
    assert "too late" in res.output.lower()
    assert not store.is_cancel_requested("r1")


def test_grace_period_is_validated():
    assert Job(image="a", command=["x"]).grace_period == 5
    with pytest.raises(ValidationError):
        Job(image="a", command=["x"], grace_period=999)


# ---------- docker executor decision order (no Docker needed) ----------

class FakeContainer:
    def __init__(self, status):
        self.status = status
        self.stopped = False

    def reload(self):
        pass

    def stop(self, timeout=None):
        self.stopped = True


def test_finished_container_wins_over_cancel():
    ex = DockerExecutor()
    ex.cancel_all()
    c = FakeContainer("exited")
    assert ex._wait(c, timeout=5, grace=1) == (False, False)
    assert not c.stopped


def test_running_container_is_stopped_on_cancel():
    ex = DockerExecutor()
    ex.cancel_all()
    c = FakeContainer("running")
    assert ex._wait(c, timeout=5, grace=1) == (False, True)
    assert c.stopped


def test_running_container_is_stopped_on_timeout():
    c = FakeContainer("running")
    assert DockerExecutor()._wait(c, timeout=0, grace=1) == (True, False)
    assert c.stopped


# ---------- real Docker: timeouts ----------

def write(tmp_path, text):
    p = tmp_path / "wf.yaml"
    p.write_text(textwrap.dedent(text))
    return str(p)


@needs_docker
def test_timeout_stops_container_quickly_and_removes_it():
    before = leftovers()
    t = time.monotonic()
    r = DockerExecutor().run("alpine:3.20", ["sleep", "30"], timeout=1, grace=5)
    assert r.timed_out and not r.success
    assert r.exit_code in (143, 137)
    assert time.monotonic() - t < 6                       # init let SIGTERM work
    assert leftovers() == before


@needs_docker
def test_graceful_stop_lets_the_job_clean_up():
    script = "trap 'echo cleaning up; exit 0' TERM; while true; do sleep 0.2; done"
    r = DockerExecutor().run("alpine:3.20", ["sh", "-c", script], timeout=1, grace=5)
    assert "cleaning up" in r.stdout
    assert r.timed_out and not r.success                  # graceful exit is still a failure


@needs_docker
def test_stubborn_job_is_force_killed_after_grace():
    t = time.monotonic()
    r = DockerExecutor().run("alpine:3.20", ["sh", "-c", "trap '' TERM; sleep 30"],
                             timeout=1, grace=1)
    assert r.exit_code == 137                             # SIGKILL
    assert time.monotonic() - t < 10


@needs_docker
def test_timeout_with_retries_cleans_up_every_attempt(tmp_path):
    p = write(tmp_path, """
        name: t
        jobs:
          slow:
            image: alpine:3.20
            command: ["sleep", "30"]
            timeout: 1
            grace_period: 2
            retry: {max_attempts: 2, delay: 0.1, backoff: 1}
          after:
            needs: [slow]
            image: alpine:3.20
            command: ["echo", "never"]
    """)
    before = leftovers()
    s = Scheduler.from_workflow(load_workflow(p))
    s.run(DockerJobExecutor())
    assert s.attempts["slow"] == 2
    assert s.results["slow"].kind == FailureKind.TIMEOUT
    assert s.state["slow"] == JobState.FAILED
    assert s.state["after"] == JobState.SKIPPED
    assert leftovers() == before


# ---------- real Docker: cancellation ----------

@needs_docker
def test_cancel_all_stops_a_running_container():
    ex = DockerExecutor()
    before = leftovers()
    out = {}
    t0 = time.monotonic()
    th = threading.Thread(
        target=lambda: out.update(r=ex.run("alpine:3.20", ["sleep", "30"], timeout=60)))
    th.start()
    deadline = time.monotonic() + 15
    while leftovers() == before and time.monotonic() < deadline:
        time.sleep(0.1)                                   # wait until it is really running
    ex.cancel_all()
    th.join(timeout=20)
    assert out["r"].cancelled and not out["r"].success
    assert time.monotonic() - t0 < 25
    assert leftovers() == before


@needs_docker
def test_cancel_before_start_creates_no_container():
    ex = DockerExecutor()
    before = leftovers()
    ex.cancel_all()
    r = ex.run("alpine:3.20", ["echo", "hi"])
    assert r.cancelled and r.container_id == ""
    assert leftovers() == before


@needs_docker
def test_scheduler_cancel_stops_real_containers(tmp_path):
    p = write(tmp_path, """
        name: t
        jobs:
          a:
            image: alpine:3.20
            command: ["sleep", "60"]
            timeout: 120
          b:
            image: alpine:3.20
            command: ["sleep", "60"]
            timeout: 120
          after:
            needs: [a, b]
            image: alpine:3.20
            command: ["echo", "never"]
    """)
    before = leftovers()
    s = Scheduler.from_workflow(load_workflow(p))
    threading.Timer(4, s.cancel).start()
    t = time.monotonic()
    s.run(DockerJobExecutor())
    assert time.monotonic() - t < 30
    assert set(s.state.values()) == {JobState.CANCELLED}
    assert leftovers() == before


def wait_for_running(runs_dir, job, timeout=45):
    db = Path(runs_dir) / "miniflow.db"
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if db.exists():
            store = StateStore(db)
            try:
                for r in store.list_runs():
                    states = {j["job_id"]: j["state"] for j in store.get_jobs(r["run_id"])}
                    if states.get(job) == "RUNNING":
                        return r["run_id"]
            finally:
                store.close()
        time.sleep(0.3)
    raise AssertionError(f"{job} never reached RUNNING")


@needs_docker
def test_cancel_a_real_run_from_another_process(tmp_path):
    """The full path: separate engine process, `miniflow cancel`, cleanup."""
    before = leftovers()
    proc = subprocess.Popen(
        [sys.executable, "-m", "miniflow", "run", "workflows/cancel-demo.yaml",
         "--runs-dir", str(tmp_path)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        run_id = wait_for_running(tmp_path, "slow_a")
        subprocess.run([sys.executable, "-m", "miniflow", "cancel", run_id,
                        "--runs-dir", str(tmp_path)], check=True)
        out, _ = proc.communicate(timeout=60)
    finally:
        if proc.poll() is None:
            proc.kill()

    assert proc.returncode == 2, out
    store = StateStore(tmp_path / "miniflow.db")
    states = {j["job_id"]: j["state"] for j in store.get_jobs(run_id)}
    assert states == {"prepare": "SUCCESS", "slow_a": "CANCELLED",
                      "slow_b": "CANCELLED", "report": "CANCELLED"}
    assert store.get_run(run_id)["status"] == "CANCELLED"
    assert leftovers() == before