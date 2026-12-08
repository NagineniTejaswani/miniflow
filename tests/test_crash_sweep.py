import threading
from collections import Counter

import pytest

from miniflow.executor import FailureKind, JobResult
from miniflow.parser import parse_workflow
from miniflow.recovery import ContainerInfo, prepare_recovery
from miniflow.scheduler import Scheduler
from miniflow.storage import StateStore

QUIET = lambda *a, **k: None

DIAMOND = """
name: sweep
jobs:
  prepare:
    image: alpine:3.20
    command: [echo]
    idempotent: IDEM
  test_a:
    needs: [prepare]
    image: alpine:3.20
    command: [echo]
    idempotent: IDEM
  test_b:
    needs: [prepare]
    image: alpine:3.20
    command: [echo]
    idempotent: IDEM
  report:
    needs: [test_a, test_b]
    image: alpine:3.20
    command: [echo]
    idempotent: IDEM
"""


def diamond(idem: bool) -> str:
    return DIAMOND.replace("IDEM", "true" if idem else "false")


class SimulatedCrash(RuntimeError):
    pass


class CrashingRecorder:
    """Forwards to the real recorder, but 'dies' just before or after the Nth write."""

    def __init__(self, inner, crash_at, when="before"):
        self.inner, self.crash_at, self.when, self.count = inner, crash_at, when, 0

    def _call(self, name, *args):
        self.count += 1
        hit = self.count == self.crash_at
        if hit and self.when == "before":
            raise SimulatedCrash(f"before write #{self.count}: {name}")
        getattr(self.inner, name)(*args)
        if hit and self.when == "after":
            raise SimulatedCrash(f"after write #{self.count}: {name}")

    def job_started(self, job_id):
        self._call("job_started", job_id)

    def job_finished(self, job_id, state, result, skipped):
        self._call("job_finished", job_id, state, result, skipped)

    def attempt_failed(self, job_id, result, delay):
        self._call("attempt_failed", job_id, result, delay)

    def run_finished(self, status):
        self._call("run_finished", status)

    def jobs_cancelled(self, job_ids):
        self._call("jobs_cancelled", job_ids)


class World:
    """A simulated Docker. It is the executor AND the container lookup,
    so containers survive an engine crash exactly like real ones do."""

    def __init__(self, fail=()):
        self.fail = set(fail)
        self.containers: dict[str, ContainerInfo] = {}
        self.effects = Counter()               # how many times each job's side effect happened
        self._lock = threading.Lock()

    # executor side
    def run(self, job_id, job):
        code = 1 if job_id in self.fail else 0
        with self._lock:
            self.effects[job_id] += 1
            cid = f"c-{job_id}-{self.effects[job_id]}"
            self.containers[job_id] = ContainerInfo(cid, "exited", exit_code=code)
        kind = FailureKind.EXIT_CODE if code else FailureKind.NONE
        return JobResult(code == 0, exit_code=code, kind=kind, container_id=cid,
                         message="ok" if code == 0 else "exit code 1")

    def release(self, container_id):
        with self._lock:
            for j, c in list(self.containers.items()):
                if c.container_id == container_id:
                    del self.containers[j]

    # lookup side
    def find_all(self, run_id):
        with self._lock:
            return dict(self.containers)

    def wait(self, info, timeout):
        return info

    def remove(self, container_id):
        self.release(container_id)


def make_run(tmp_path, text):
    store = StateStore(tmp_path / "miniflow.db")
    wf = parse_workflow(text)
    store.create_run("r1", wf.name, text, str(tmp_path), list(wf.jobs), 4)
    return store, wf


def first_life(store, wf, world, crash_at, when):
    s = Scheduler.from_workflow(
        wf, recorder=CrashingRecorder(store.recorder("r1"), crash_at, when))
    try:
        s.run(world)
    except SimulatedCrash:
        pass


def recover_life(store, world, crash_at=None, when="before"):
    with store.conn:                                   # the dead engine stopped heartbeating
        store.conn.execute("UPDATE runs SET heartbeat_at=0")
    prepared = prepare_recovery(store, "r1", world, stale_after=5, log=QUIET)
    if prepared is None:                               # run already finished: nothing to do
        return
    scheduler, _plan = prepared
    scheduler.recorder = CrashingRecorder(scheduler.recorder, crash_at, when)
    try:
        scheduler.run(world)
    except SimulatedCrash:
        pass


def check_invariants(store, wf, world, idem, fail):
    run = store.get_run("r1")
    st = {j["job_id"]: j["state"] for j in store.get_jobs("r1")}
    assert run["status"] in ("SUCCESS", "FAILED")                      # I8: it finished
    assert set(st.values()) <= {"SUCCESS", "FAILED", "SKIPPED"}        # I1
    for name, job in wf.jobs.items():
        deps = [st[d] for d in job.needs]
        if st[name] == "SUCCESS":
            assert all(d == "SUCCESS" for d in deps)                   # I2
        if st[name] == "SKIPPED":
            assert any(d in ("FAILED", "SKIPPED") for d in deps)       # I3
        if st[name] == "FAILED":
            assert all(d == "SUCCESS" for d in deps)
        assert world.effects[name] <= 1                                # I4: never twice
        open_attempts = [a for a in store.get_attempts("r1", name) if a["finished_at"] is None]
        assert open_attempts == []                                     # I5
    assert (run["status"] == "SUCCESS") == all(s == "SUCCESS" for s in st.values())  # I6
    assert world.containers == {}                                      # I7
    if idem and not fail:
        assert run["status"] == "SUCCESS"        # idempotent jobs can always be rerun


@pytest.mark.chaos
@pytest.mark.parametrize("fail", [(), ("test_a",)], ids=["all-ok", "test_a-fails"])
@pytest.mark.parametrize("idem", [False, True], ids=["not-idempotent", "idempotent"])
@pytest.mark.parametrize("when", ["before", "after"])
@pytest.mark.parametrize("crash_at", range(1, 10))
def test_crash_at_every_database_write(tmp_path, crash_at, when, idem, fail):
    store, wf = make_run(tmp_path, diamond(idem))
    world = World(fail)
    first_life(store, wf, world, crash_at, when)
    recover_life(store, world)
    check_invariants(store, wf, world, idem, fail)


@pytest.mark.chaos
@pytest.mark.parametrize("idem", [False, True], ids=["not-idempotent", "idempotent"])
@pytest.mark.parametrize("when2", ["before", "after"])
@pytest.mark.parametrize("crash2", [1, 2, 3])
@pytest.mark.parametrize("crash1", [2, 5, 8])
def test_crash_during_recovery_then_recover_again(tmp_path, crash1, crash2, when2, idem):
    store, wf = make_run(tmp_path, diamond(idem))
    world = World()
    first_life(store, wf, world, crash1, "before")
    recover_life(store, world, crash2, when2)          # the recoverer crashes too
    recover_life(store, world)                         # third engine finishes the job
    check_invariants(store, wf, world, idem, ())