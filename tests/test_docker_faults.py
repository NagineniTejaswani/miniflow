import threading
import time
import uuid

import docker
import pytest
import requests
from docker.errors import APIError, NotFound

from miniflow.docker_executor import (ContainerResult, DockerExecutor,
                                      DockerJobExecutor, ImageNotApproved)
from miniflow.executor import FailureKind
from miniflow.models import Job, JobState
from miniflow.scheduler import Scheduler
from miniflow.storage import StateStore, MAX_LOG_CHARS


def docker_available() -> bool:
    try:
        docker.from_env().ping()
        return True
    except Exception:
        return False


needs_docker = pytest.mark.skipif(not docker_available(), reason="Docker not running")


def docker_test(fn):
    return pytest.mark.docker(needs_docker(fn))


JOB = Job(image="alpine:3.20", command=["echo"])


class Stub:
    def __init__(self, result=None, error=None):
        self.result, self.error = result, error

    def run(self, image, command, **kw):
        if self.error:
            raise self.error
        return self.result


# ---------- no Docker needed: how the adapter reads failures ----------

@pytest.mark.parametrize("code", [1, 2, 126, 127, 137, 139, 143])
def test_any_nonzero_exit_code_is_a_failed_job(code):
    r = DockerJobExecutor(Stub(ContainerResult(code, "", "", False, False, "c1"))).run("j", JOB)
    assert not r.success and r.kind == FailureKind.EXIT_CODE and r.exit_code == code


@pytest.mark.parametrize("error", [
    ImageNotApproved("not approved"),
    APIError("api broke"),
    NotFound("container gone"),
    requests.exceptions.ConnectionError("daemon down"),
], ids=["not-approved", "api-error", "not-found", "connection-error"])
def test_docker_level_errors_become_startup_errors(error):
    r = DockerJobExecutor(Stub(error=error)).run("j", JOB)
    assert not r.success and r.kind == FailureKind.STARTUP_ERROR


def test_unexpected_exception_is_contained_by_the_scheduler():
    s = Scheduler({"a": [], "b": ["a"]}, jobs={"a": JOB, "b": JOB})
    s.run(DockerJobExecutor(Stub(error=ValueError("bug in the adapter"))))
    assert s.state["a"] == JobState.FAILED
    assert s.results["a"].kind == FailureKind.INTERNAL_ERROR
    assert s.state["b"] == JobState.SKIPPED


def test_unreachable_docker_daemon_is_a_startup_error():
    ex = DockerExecutor()
    ex._client = docker.DockerClient(base_url="tcp://127.0.0.1:1", version="1.41", timeout=2)
    t = time.monotonic()
    r = DockerJobExecutor(ex).run("j", JOB)
    assert not r.success and r.kind == FailureKind.STARTUP_ERROR
    assert time.monotonic() - t < 15                                 # I8: no hang


# ---------- real Docker ----------

def leftovers() -> set[str]:
    c = docker.from_env()
    return {x.id for x in c.containers.list(all=True, filters={"label": "miniflow=1"})}


def run_in_thread(fn):
    out = {}
    t = threading.Thread(target=lambda: out.update(result=fn()))
    t.start()
    return t, out


def wait_for_container(run_label, timeout=25):
    client = docker.from_env()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        found = client.containers.list(filters={"label": f"miniflow.run={run_label}"})
        if found:
            return found[0]
        time.sleep(0.1)
    raise AssertionError("container never started")


@docker_test
def test_command_not_found():
    r = DockerExecutor().run("alpine:3.20", ["definitely-not-a-command"])
    assert not r.success and r.exit_code in (126, 127)


@docker_test
def test_container_killed_from_outside():
    label = f"kill-{uuid.uuid4().hex[:8]}"
    ex = DockerExecutor()
    t, out = run_in_thread(lambda: ex.run(
        "alpine:3.20", ["sleep", "30"], timeout=60,
        labels={"miniflow.run": label, "miniflow.job": "j"}))
    wait_for_container(label).kill()                  # like `docker kill`
    t.join(30)
    r = out["result"]
    assert not t.is_alive()
    assert r.exit_code == 137 and not r.oom_killed and not r.timed_out and not r.success
    assert r.reason == "exit code 137"
    left = docker.from_env().containers.list(all=True, filters={"label": f"miniflow.run={label}"})
    assert left == []


@docker_test
def test_container_removed_from_outside_does_not_hang_the_engine():
    label = f"rm-{uuid.uuid4().hex[:8]}"
    job = Job(image="alpine:3.20", command=["sleep", "30"], timeout=60)
    ex = DockerJobExecutor(run_id=label)
    t, out = run_in_thread(lambda: ex.run("j", job))
    wait_for_container(label).remove(force=True)      # like `docker rm -f`
    t.join(40)
    assert not t.is_alive()                           # I8
    assert not out["result"].success                  # classification is imperfect: see L6


@docker_test
def test_job_cannot_reach_the_network():
    r = DockerExecutor().run(
        "alpine:3.20",
        ["sh", "-c", "wget -T 2 -q -O /dev/null http://1.1.1.1 && echo REACHED || exit 7"])
    assert r.exit_code == 7 and "REACHED" not in r.stdout


@docker_test
def test_memory_bombs_side_by_side_do_not_hurt_the_engine():
    bomb = Job(image="python:3.12-slim",
               command=["python", "-c", "x = b'x' * (300 * 1024 * 1024)"])
    names = ["a", "b", "c"]
    before = leftovers()
    s = Scheduler({n: [] for n in names}, jobs={n: bomb for n in names}, max_concurrency=3)
    s.run(DockerJobExecutor(mem_limit="64m"))
    assert all(s.results[n].kind == FailureKind.OOM for n in names)
    assert all(s.state[n] == JobState.FAILED for n in names)
    assert leftovers() == before                      # I7


@docker_test
def test_several_timeouts_at_once_are_all_stopped_and_cleaned_up():
    slow = Job(image="alpine:3.20", command=["sleep", "30"], timeout=1, grace_period=2)
    names = ["a", "b", "c", "d"]
    before = leftovers()
    t = time.monotonic()
    s = Scheduler({n: [] for n in names}, jobs={n: slow for n in names}, max_concurrency=4)
    s.run(DockerJobExecutor())
    assert time.monotonic() - t < 30
    assert all(s.results[n].kind == FailureKind.TIMEOUT for n in names)
    assert leftovers() == before


# ---------- scenario S1: log bomb ----------

@docker_test
def test_5mb_of_output_is_read_fully_into_memory():
    """Characterization: Docker's logs are read whole. See limitation L7."""
    r = DockerExecutor().run("alpine:3.20", ["sh", "-c", "yes x | head -c 5000000"])
    assert r.success and len(r.stdout) > 4_000_000