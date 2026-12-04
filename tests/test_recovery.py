import threading
import time
from pathlib import Path

import docker
import pytest
from docker.errors import NotFound

from miniflow.cancel import watch_for_cancel
from miniflow.docker_executor import DockerContainerLookup, DockerExecutor, DockerJobExecutor
from miniflow.executor import FailureKind, FakeExecutor, JobResult, kind_for
from miniflow.models import JobState
from miniflow.parser import load_workflow, parse_workflow
from miniflow.recovery import ContainerInfo, Decision, classify, prepare_recovery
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

QUIET = lambda *a, **k: None
WF = "workflows/parallel.yaml"          # prepare -> test_a, test_b -> report

IDEMPOTENT_WF = """
name: t
jobs:
  a:
    image: alpine:3.20
    command: ["echo"]
    idempotent: true
  b:
    needs: [a]
    image: alpine:3.20
    command: ["echo"]
"""

RETRY_WF = """
name: t
jobs:
  a:
    image: alpine:3.20
    command: ["echo"]
    retry: {max_attempts: 3, delay: 30, backoff: 1}
"""


# ---------- helpers ----------

def exited(cid, code=0, **kw):
    return ContainerInfo(cid, "exited", exit_code=code, **kw)


class FakeLookup:
    def __init__(self, containers=None):
        self.containers = containers or {}
        self.removed: list[str] = []
        self.waited: list[str] = []

    def find_all(self, run_id):
        return dict(self.containers)

    def wait(self, info, timeout):
        self.waited.append(info.container_id)
        return exited(info.container_id)

    def remove(self, container_id):
        self.removed.append(container_id)


class ReleasingExecutor(FakeExecutor):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.released: list[str] = []

    def release(self, container_id):
        self.released.append(container_id)


def crashed_run(tmp_path, done=(), running=(), wf_path=WF, run_id="r1"):
    """Build the database exactly as a dead engine would have left it."""
    store = StateStore(tmp_path / "miniflow.db")
    text = Path(wf_path).read_text(encoding="utf-8")
    wf = parse_workflow(text)
    store.create_run(run_id, wf.name, text, str(tmp_path), list(wf.jobs), 4)
    ok = JobResult(True, exit_code=0)
    for j in done:
        store.job_started(run_id, j)
        store.job_finished(run_id, j, JobState.SUCCESS, ok, [])
    for j in running:
        store.job_started(run_id, j)
    with store.conn:
        store.conn.execute("UPDATE runs SET heartbeat_at=0")     # engine long dead
    return store


def recover(store, lookup, run_id="r1"):
    prepared = prepare_recovery(store, run_id, lookup, stale_after=5, log=QUIET)
    assert prepared is not None
    scheduler, plan = prepared
    ex = ReleasingExecutor()
    scheduler.run(ex)
    return scheduler, plan, ex


def states(store, run_id="r1"):
    return {j["job_id"]: j["state"] for j in store.get_jobs(run_id)}


def yaml_file(tmp_path, text):
    p = tmp_path / "wf.yaml"
    p.write_text(text)
    return str(p)


# ---------- the decision table (pure) ----------

@pytest.mark.parametrize("container,idem,expected", [
    (None, False, Decision.FAIL_UNKNOWN),
    (None, True, Decision.RERUN_UNKNOWN),
    (ContainerInfo("c", "created"), False, Decision.NEVER_STARTED),
    (ContainerInfo("c", "running"), False, Decision.STILL_RUNNING),
    (ContainerInfo("c", "exited", exit_code=0), False, Decision.COMPLETED),
])
def test_classify(container, idem, expected):
    assert classify(container, idem) == expected


def test_kind_for_priority():
    assert kind_for(0) == FailureKind.NONE
    assert kind_for(3) == FailureKind.EXIT_CODE
    assert kind_for(137, oom_killed=True) == FailureKind.OOM
    assert kind_for(137, timed_out=True) == FailureKind.TIMEOUT


# ---------- recovery behaviour (no Docker) ----------

def test_finished_container_is_adopted_not_rerun(tmp_path):
    """The independent challenge: container done, result never saved."""
    store = crashed_run(tmp_path, done=["prepare"], running=["test_a", "test_b"])
    lookup = FakeLookup({"test_a": exited("c1", stdout="A"), "test_b": exited("c2")})
    s, plan, ex = recover(store, lookup)
    assert ex.executed == ["report"]                       # test_a, test_b NOT run again
    assert set(states(store).values()) == {"SUCCESS"}
    assert len(store.get_attempts("r1", "test_a")) == 1    # still a single attempt
    assert store.get_attempts("r1", "test_a")[0]["stdout"] == "A"
    assert store.get_run("r1")["status"] == "SUCCESS"
    assert sorted(ex.released) == ["c1", "c2"]             # evidence released after recording


def test_failed_container_is_recorded_and_downstream_skipped(tmp_path):
    store = crashed_run(tmp_path, done=["prepare"], running=["test_a", "test_b"])
    lookup = FakeLookup({"test_a": exited("c1", code=3), "test_b": exited("c2")})
    s, _, ex = recover(store, lookup)
    assert states(store)["test_a"] == "FAILED"
    assert states(store)["report"] == "SKIPPED"
    assert ex.executed == []
    assert store.get_attempts("r1", "test_a")[0]["failure_kind"] == "EXIT_CODE"


def test_still_running_container_is_waited_for(tmp_path):
    store = crashed_run(tmp_path, running=["prepare"])
    lookup = FakeLookup({"prepare": ContainerInfo("c5", "running")})
    s, _, ex = recover(store, lookup)
    assert lookup.waited == ["c5"]
    assert "prepare" not in ex.executed
    assert states(store)["prepare"] == "SUCCESS"


def test_no_container_and_not_idempotent_fails_loudly(tmp_path):
    store = crashed_run(tmp_path, done=["prepare"], running=["test_a", "test_b"])
    s, _, ex = recover(store, FakeLookup())
    assert ex.executed == []                               # nothing guessed, nothing rerun
    st = states(store)
    assert st["test_a"] == st["test_b"] == "FAILED" and st["report"] == "SKIPPED"
    assert store.get_attempts("r1", "test_a")[0]["failure_kind"] == "UNKNOWN_OUTCOME"


def test_no_container_but_idempotent_is_rerun(tmp_path):
    p = yaml_file(tmp_path, IDEMPOTENT_WF)
    store = crashed_run(tmp_path, running=["a"], wf_path=p)
    s, _, ex = recover(store, FakeLookup())
    assert ex.executed == ["a", "b"]
    rows = store.get_attempts("r1", "a")
    assert [r["status"] for r in rows] == ["FAILED", "SUCCESS"]
    assert rows[0]["failure_kind"] == "INTERRUPTED"
    assert store.get_run("r1")["status"] == "SUCCESS"


def test_created_but_never_started_container_is_always_safe_to_rerun(tmp_path):
    store = crashed_run(tmp_path, running=["prepare"])          # NOT idempotent
    lookup = FakeLookup({"prepare": ContainerInfo("c9", "created")})
    s, _, ex = recover(store, lookup)
    assert ex.executed[0] == "prepare"
    assert "c9" in lookup.removed
    assert states(store)["prepare"] == "SUCCESS"


def test_retrying_job_resumes_with_its_attempt_count(tmp_path):
    p = yaml_file(tmp_path, RETRY_WF)
    store = crashed_run(tmp_path, running=["a"], wf_path=p)
    store.attempt_failed("r1", "a", JobResult(False, exit_code=1,
                         kind=FailureKind.EXIT_CODE, message="x"))
    assert states(store)["a"] == "RETRYING"
    t = time.monotonic()
    s, _, ex = recover(store, FakeLookup())
    assert time.monotonic() - t < 5                        # did not sit out the 30 s wait
    assert ex.executed == ["a"]
    assert len(store.get_attempts("r1", "a")) == 2
    assert states(store)["a"] == "SUCCESS"


def test_leftover_container_of_a_finished_job_is_removed(tmp_path):
    store = crashed_run(tmp_path, done=["prepare"])
    lookup = FakeLookup({"prepare": exited("old")})
    recover(store, lookup)
    assert "old" in lookup.removed


def test_run_with_everything_done_is_just_closed(tmp_path):
    store = crashed_run(tmp_path, done=["prepare", "test_a", "test_b", "report"])
    s, _, ex = recover(store, FakeLookup())
    assert ex.executed == []
    assert store.get_run("r1")["status"] == "SUCCESS"


def test_cancel_requested_before_crash_is_honoured(tmp_path):
    store = crashed_run(tmp_path, done=["prepare"])
    assert store.request_cancel("r1")
    s, _, ex = recover(store, FakeLookup())
    assert ex.executed == []
    assert states(store)["test_a"] == "CANCELLED"
    assert store.get_run("r1")["status"] == "CANCELLED"


# ---------- ownership: never steal a live run ----------

def test_live_engine_is_not_taken_over(tmp_path):
    store = crashed_run(tmp_path, running=["prepare"])
    store.heartbeat("r1")                                  # engine just proved it is alive
    assert prepare_recovery(store, "r1", FakeLookup(), stale_after=5, log=QUIET) is None


def test_only_one_recoverer_wins(tmp_path):
    store = crashed_run(tmp_path, running=["prepare"])
    assert prepare_recovery(store, "r1", FakeLookup(), stale_after=5, log=QUIET) is not None
    assert prepare_recovery(store, "r1", FakeLookup(), stale_after=5, log=QUIET) is None


def test_finished_run_cannot_be_claimed(tmp_path):
    store = crashed_run(tmp_path, done=["prepare"])
    store.run_finished("r1", "FAILED")
    assert not store.claim_run("r1", 0)


def test_watcher_writes_heartbeats(tmp_path):
    store = crashed_run(tmp_path, running=["prepare"])      # heartbeat starts at 0
    stop = threading.Event()
    watch_for_cancel(tmp_path / "miniflow.db", "r1", Scheduler({"a": []}), stop,
                     interval=0.05, beat_every=0.05)
    time.sleep(0.5)
    stop.set()
    assert store.get_run("r1")["heartbeat_at"] > 0


def test_old_database_gets_heartbeat_column(tmp_path):
    import sqlite3
    db = tmp_path / "old.db"
    c = sqlite3.connect(db)
    c.executescript(
        "CREATE TABLE runs (run_id TEXT PRIMARY KEY, workflow_name TEXT NOT NULL,"
        " workflow_yaml TEXT NOT NULL, workspace TEXT NOT NULL,"
        " max_concurrency INTEGER NOT NULL, status TEXT NOT NULL,"
        " created_at TEXT NOT NULL, finished_at TEXT);")
    c.close()
    cols = {r["name"] for r in StateStore(db).conn.execute("PRAGMA table_info(runs)")}
    assert {"heartbeat_at", "cancel_requested"} <= cols


# ---------- real Docker ----------

@needs_docker
def test_retained_container_lives_until_released():
    ex = DockerExecutor(retain=True)
    r = ex.run("alpine:3.20", ["echo", "hi"],
               labels={"miniflow.run": "t-retain", "miniflow.job": "j"})
    found = DockerContainerLookup(ex).find_all("t-retain")["j"]
    assert found.status == "exited" and found.exit_code == 0
    ex.release(r.container_id)
    with pytest.raises(NotFound):
        ex.client.containers.get(r.container_id)


CRASH_WF = """
name: crash-demo
jobs:
  charge:
    image: alpine:3.20
    command: ["sh", "-c", "echo charged >> /workspace/ledger.txt"]
  receipt:
    needs: [charge]
    image: alpine:3.20
    command: ["sh", "-c", "cp /workspace/ledger.txt /workspace/receipt.txt"]
"""


class SimulatedCrash(RuntimeError):
    pass


class CrashingRecorder:
    """Passes everything to the real recorder, except it 'dies' just before
    the result of one job is written."""

    def __init__(self, inner, crash_on):
        self.inner, self.crash_on = inner, crash_on

    def job_started(self, job_id):
        self.inner.job_started(job_id)

    def job_finished(self, job_id, state, result, skipped):
        if job_id == self.crash_on:
            raise SimulatedCrash()
        self.inner.job_finished(job_id, state, result, skipped)

    def attempt_failed(self, job_id, result, delay):
        self.inner.attempt_failed(job_id, result, delay)

    def run_finished(self, status):
        self.inner.run_finished(status)

    def jobs_cancelled(self, job_ids):
        self.inner.jobs_cancelled(job_ids)


@needs_docker
def test_container_finished_but_result_never_recorded(tmp_path):
    """The challenge, end to end with real containers: the side effect
    (a ledger line) must happen exactly once."""
    p = yaml_file(tmp_path, CRASH_WF)
    wf = load_workflow(p)
    _, ws = create_run_workspace(str(tmp_path / "runs"), run_id="r1")
    store = StateStore(tmp_path / "miniflow.db")
    store.create_run("r1", wf.name, Path(p).read_text(), str(ws), list(wf.jobs), 4)
    client = docker.from_env()
    try:
        # life 1: the container finishes, then the engine "dies" before saving the result
        s1 = Scheduler.from_workflow(
            wf, recorder=CrashingRecorder(store.recorder("r1"), "charge"))
        with pytest.raises(SimulatedCrash):
            s1.run(DockerJobExecutor(workspace=str(ws), run_id="r1", retain=True))
        assert states(store)["charge"] == "RUNNING"                  # database is behind
        assert (ws / "ledger.txt").read_text().count("charged") == 1  # but it DID happen

        # life 2: a new engine reconciles and continues
        with store.conn:
            store.conn.execute("UPDATE runs SET heartbeat_at=0")
        scheduler, _ = prepare_recovery(store, "r1", DockerContainerLookup(),
                                        stale_after=5, log=QUIET)
        scheduler.run(DockerJobExecutor(workspace=str(ws), run_id="r1", retain=True))

        assert set(states(store).values()) == {"SUCCESS"}
        assert (ws / "ledger.txt").read_text().count("charged") == 1  # NOT charged twice
        assert len(store.get_attempts("r1", "charge")) == 1
        assert (ws / "receipt.txt").exists()
        assert store.get_run("r1")["status"] == "SUCCESS"
        assert client.containers.list(all=True,
                                      filters={"label": "miniflow.run=r1"}) == []
    finally:
        for c in client.containers.list(all=True, filters={"label": "miniflow.run=r1"}):
            c.remove(force=True)