import docker
import pytest

from miniflow.docker_executor import DockerJobExecutor
from miniflow.executor import FailureKind, JobResult
from miniflow.models import Job, JobState
from miniflow.scheduler import Scheduler
from miniflow.storage import MAX_LOG_CHARS, StateStore
from miniflow.workspace import create_run_workspace


def docker_available() -> bool:
    try:
        docker.from_env().ping()
        return True
    except Exception:
        return False


needs_docker = pytest.mark.skipif(not docker_available(), reason="Docker not running")


def docker_test(fn):
    return pytest.mark.docker(needs_docker(fn))


def make(tmp_path):
    store = StateStore(tmp_path / "miniflow.db")
    store.create_run("r1", "t", "name: t", str(tmp_path), ["a"], 1)
    store.job_started("r1", "a")
    return store


# ---------- S1: log bomb ----------

def test_s1_huge_output_is_capped_in_the_database(tmp_path):
    store = make(tmp_path)
    flood = JobResult(True, exit_code=0, stdout="x" * 5_000_000, stderr="e" * 5_000_000)
    store.job_finished("r1", "a", JobState.SUCCESS, flood, [])
    a = store.get_attempts("r1", "a")[0]
    assert len(a["stdout"]) == MAX_LOG_CHARS and len(a["stderr"]) == MAX_LOG_CHARS


def test_s1_truncation_keeps_the_head_and_loses_the_tail(tmp_path):
    """Characterization (limitation L7): the real error is usually at the END."""
    store = make(tmp_path)
    out = "x" * 100_000 + "FATAL: the real error"
    store.job_finished("r1", "a", JobState.FAILED,
                       JobResult(False, exit_code=1, kind=FailureKind.EXIT_CODE, stdout=out), [])
    assert "FATAL" not in store.get_attempts("r1", "a")[0]["stdout"]


# ---------- S2: zombie engine ----------

@pytest.mark.xfail(strict=True, reason="Known limitation L1: no fencing token, last writer wins")
def test_s2_late_zombie_engine_cannot_overwrite_a_recovered_result(tmp_path):
    store = make(tmp_path)
    # Engine B (recovery) decides the outcome while engine A is frozen
    store.job_finished("r1", "a", JobState.FAILED,
                       JobResult(False, kind=FailureKind.UNKNOWN_OUTCOME, message="unknown"), [])
    # Engine A wakes up after its pause and reports its own, stale result
    store.job_finished("r1", "a", JobState.SUCCESS, JobResult(True, exit_code=0), [])
    state = store.get_jobs("r1")[0]["state"]
    assert state == "FAILED"                                  # desired: terminal state is final
    assert store.get_attempts("r1", "a")[0]["status"] == "FAILED"


# ---------- S3: workspace collision ----------

@docker_test
def test_s3_two_parallel_jobs_writing_one_file_silently_collide(tmp_path):
    """Characterization (limitation L8): both succeed, one result is lost."""
    _, ws = create_run_workspace(str(tmp_path / "runs"), run_id="r1")
    jobs = {n: Job(image="alpine:3.20",
                   command=["sh", "-c", f"sleep 1; echo {n} > /workspace/result.txt"])
            for n in ("A", "B")}
    s = Scheduler({"A": [], "B": []}, jobs=jobs, max_concurrency=2)
    s.run(DockerJobExecutor(workspace=str(ws)))
    assert all(st == JobState.SUCCESS for st in s.state.values())   # no error raised
    assert (ws / "result.txt").read_text().strip() in ("A", "B")    # one value silently won