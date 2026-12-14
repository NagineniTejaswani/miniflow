from typer.testing import CliRunner

from miniflow.cli import app
from miniflow.executor import FailureKind, JobResult
from miniflow.models import JobState
from miniflow.storage import StateStore


def setup(tmp_path):
    store = StateStore(tmp_path / "miniflow.db")
    store.create_run("r1", "t", "name: t", str(tmp_path), ["a"], 1)
    store.job_started("r1", "a")
    store.attempt_failed("r1", "a", JobResult(
        False, exit_code=1, kind=FailureKind.EXIT_CODE, stdout="first try", stderr="boom",
        message="exit code 1"))
    store.job_started("r1", "a")
    store.job_finished("r1", "a", JobState.SUCCESS,
                       JobResult(True, exit_code=0, stdout="second try"), [])
    return store


def logs(tmp_path, *args):
    return CliRunner().invoke(app, ["logs", *args, "--runs-dir", str(tmp_path)])


def test_logs_shows_every_attempt(tmp_path):
    setup(tmp_path)
    res = logs(tmp_path, "r1", "a")
    assert res.exit_code == 0
    assert "attempt 1" in res.output and "first try" in res.output and "boom" in res.output
    assert "attempt 2" in res.output and "second try" in res.output


def test_logs_can_select_one_attempt(tmp_path):
    setup(tmp_path)
    res = logs(tmp_path, "r1", "a", "--attempt", "2")
    assert "second try" in res.output and "first try" not in res.output


def test_logs_unknown_run_job_or_attempt(tmp_path):
    setup(tmp_path)
    assert logs(tmp_path, "nope", "a").exit_code == 1
    assert logs(tmp_path, "r1", "ghost").exit_code == 1
    assert logs(tmp_path, "r1", "a", "--attempt", "9").exit_code == 1


def test_logs_work_after_the_store_is_reopened(tmp_path):
    setup(tmp_path).close()
    assert "second try" in logs(tmp_path, "r1", "a").output