import sqlite3
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from miniflow.cli import app
from miniflow.executor import FailureKind, FakeExecutor, JobResult
from miniflow.models import JobState
from miniflow.parser import load_workflow
from miniflow.scheduler import Scheduler
from miniflow.storage import StateStore

WF = "workflows/parallel.yaml"


def make_run(tmp_path, wf_path=WF, run_id="r1"):
    store = StateStore(tmp_path / "miniflow.db")
    wf = load_workflow(wf_path)
    store.create_run(run_id, wf.name, Path(wf_path).read_text(encoding="utf-8"),
                     str(tmp_path / "ws"), list(wf.jobs), 4)
    return store, wf


def states(store, run_id="r1"):
    return {j["job_id"]: j["state"] for j in store.get_jobs(run_id)}


def run_scheduler(store, wf, fail=None, run_id="r1"):
    s = Scheduler.from_workflow(wf, recorder=store.recorder(run_id))
    s.run(FakeExecutor(fail=fail))
    return s


# ---------- schema ----------

def test_schema_has_three_tables(tmp_path):
    store = StateStore(tmp_path / "x.db")
    names = {r[0] for r in store.conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"runs", "job_executions", "job_attempts"} <= names


def test_foreign_keys_are_enforced(tmp_path):
    store = StateStore(tmp_path / "x.db")
    with pytest.raises(sqlite3.IntegrityError):
        with store.conn:
            store.conn.execute(
                "INSERT INTO job_executions (run_id, job_id, state, updated_at)"
                " VALUES ('ghost', 'a', 'PENDING', 'now')")


# ---------- writes ----------

def test_create_run_registers_all_jobs_pending(tmp_path):
    store, wf = make_run(tmp_path)
    assert store.get_run("r1")["status"] == "RUNNING"
    assert set(states(store).values()) == {"PENDING"}
    assert set(states(store)) == set(wf.jobs)


def test_job_started_creates_running_attempt(tmp_path):
    store, _ = make_run(tmp_path)
    store.job_started("r1", "prepare")
    assert states(store)["prepare"] == "RUNNING"
    a = store.get_attempts("r1", "prepare")[0]
    assert a["attempt_no"] == 1 and a["status"] == "RUNNING" and a["finished_at"] is None


def test_job_finished_saves_result(tmp_path):
    store, _ = make_run(tmp_path)
    store.job_started("r1", "prepare")
    r = JobResult(True, exit_code=0, stdout="hello")
    store.job_finished("r1", "prepare", JobState.SUCCESS, r, [])
    a = store.get_attempts("r1", "prepare")[0]
    assert a["status"] == "SUCCESS" and a["stdout"] == "hello" and a["finished_at"]
    assert states(store)["prepare"] == "SUCCESS"


def test_failure_saves_attempt_and_skipped_jobs_together(tmp_path):
    store, _ = make_run(tmp_path)
    store.job_started("r1", "prepare")
    r = JobResult(False, exit_code=2, kind=FailureKind.EXIT_CODE, message="exit code 2")
    store.job_finished("r1", "prepare", JobState.FAILED, r, ["test_a", "test_b", "report"])
    st = states(store)
    assert st["prepare"] == "FAILED"
    assert st["test_a"] == st["test_b"] == st["report"] == "SKIPPED"
    a = store.get_attempts("r1", "prepare")[0]
    assert a["exit_code"] == 2 and a["failure_kind"] == "EXIT_CODE"


def test_transaction_rolls_back_completely_on_error(tmp_path):
    """Atomicity: if the last statement fails, the earlier ones are undone."""
    store, _ = make_run(tmp_path)
    store.job_started("r1", "prepare")
    r = JobResult(True, exit_code=0)
    with pytest.raises(sqlite3.Error):
        store.job_finished("r1", "prepare", JobState.SUCCESS, r, [object()])  # bad value
    assert states(store)["prepare"] == "RUNNING"                       # unchanged
    assert store.get_attempts("r1", "prepare")[0]["status"] == "RUNNING"


# ---------- scheduler + store together ----------

def test_successful_run_is_fully_persisted(tmp_path):
    store, wf = make_run(tmp_path)
    run_scheduler(store, wf)
    assert set(states(store).values()) == {"SUCCESS"}
    run = store.get_run("r1")
    assert run["status"] == "SUCCESS" and run["finished_at"]


def test_failed_run_persists_failed_and_skipped(tmp_path):
    store, wf = make_run(tmp_path, "workflows/failure-demo.yaml")
    run_scheduler(store, wf, fail={"broken"})
    assert states(store) == {"build": "SUCCESS", "broken": "FAILED", "deploy": "SKIPPED"}
    assert store.get_run("r1")["status"] == "FAILED"


def test_scheduler_still_works_without_a_recorder():
    wf = load_workflow(WF)
    s = Scheduler.from_workflow(wf)
    s.run(FakeExecutor())
    assert s.is_finished()


# ---------- durability and reconstruction ----------

def test_state_survives_reopening_the_database(tmp_path):
    store, wf = make_run(tmp_path)
    run_scheduler(store, wf)
    store.close()
    reopened = StateStore(tmp_path / "miniflow.db")
    assert set(states(reopened).values()) == {"SUCCESS"}


def test_unfinished_run_can_be_reconstructed_after_crash(tmp_path):
    """Simulate a crash: jobs started, engine died, nothing else recorded."""
    store, _ = make_run(tmp_path)
    store.job_started("r1", "prepare")
    r = JobResult(True, exit_code=0)
    store.job_finished("r1", "prepare", JobState.SUCCESS, r, [])
    store.job_started("r1", "test_a")            # in flight when the "crash" happens
    store.close()                                # process dies here

    new = StateStore(tmp_path / "miniflow.db")   # a fresh process
    run = new.get_run("r1")
    assert run["status"] == "RUNNING"            # never marked finished
    assert run["workspace"]                      # we know where files are

    graph = {n: j.get("needs", []) for n, j in
             yaml.safe_load(run["workflow_yaml"])["jobs"].items()}
    assert graph["report"] == ["test_a", "test_b"]   # graph rebuilt from the snapshot

    st = states(new)
    assert st["prepare"] == "SUCCESS"
    assert st["test_a"] == "RUNNING"             # the ambiguous one
    assert st["test_b"] == "PENDING"
    in_flight = [a for a in new.get_attempts("r1", "test_a") if a["finished_at"] is None]
    assert len(in_flight) == 1


# ---------- status command ----------

def test_status_command_shows_run(tmp_path):
    store, wf = make_run(tmp_path, "workflows/failure-demo.yaml")
    run_scheduler(store, wf, fail={"broken"})
    res = CliRunner().invoke(app, ["status", "r1", "--runs-dir", str(tmp_path)])
    assert res.exit_code == 0
    assert "failure-demo" in res.output
    assert "FAILED" in res.output and "SKIPPED" in res.output


def test_status_unknown_run_exits_1(tmp_path):
    StateStore(tmp_path / "miniflow.db")
    res = CliRunner().invoke(app, ["status", "nope", "--runs-dir", str(tmp_path)])
    assert res.exit_code == 1


def test_status_without_id_lists_runs(tmp_path):
    make_run(tmp_path)
    res = CliRunner().invoke(app, ["status", "--runs-dir", str(tmp_path)])
    assert res.exit_code == 0 and "r1" in res.output