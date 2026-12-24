import subprocess
import time
from pathlib import Path

import docker
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from miniflow.api.app import create_app
from miniflow.api.launcher import SubprocessLauncher
from miniflow.cli import app as cli_app
from miniflow.parser import parse_workflow
from miniflow.storage import StateStore

PIPE = """
name: pipe
jobs:
  prepare: {image: alpine:3.20, command: [echo]}
  report: {needs: [prepare], image: alpine:3.20, command: [echo]}
"""
HELLO = "name: hello\njobs:\n  greet: {image: alpine:3.20, command: [echo, hi]}\n"


class FakeLauncher:
    def __init__(self, fail=False):
        self.started, self.recovered, self.fail = [], [], fail

    def start(self, run_id):
        if self.fail:
            raise OSError("cannot spawn")
        self.started.append(run_id)

    def recover(self, run_id):
        self.recovered.append(run_id)


@pytest.fixture
def env(tmp_path):
    store = StateStore(tmp_path / "miniflow.db")
    launcher = FakeLauncher()
    client = TestClient(create_app(str(tmp_path), launcher=launcher))
    return store, client, launcher, tmp_path


def save(c, text=PIPE):
    r = c.post("/api/workflows", json={"yaml": text})
    assert r.status_code == 201, r.text
    return r.json()


def start(c, wid, **body):
    return c.post(f"/api/workflows/{wid}/runs", json=body)


def make_crashed(store, run_id="dead"):
    wf = parse_workflow(PIPE)
    store.create_run(run_id, wf.name, PIPE, "ws", list(wf.jobs), 4)
    store.job_started(run_id, "prepare")
    with store.conn:
        store.conn.execute("UPDATE runs SET heartbeat_at=0 WHERE run_id=?", (run_id,))


# ---------- saved workflows ----------

def test_save_list_read_update_delete(env):
    _, c, _, _ = env
    wf = save(c)
    assert wf["name"] == "pipe" and wf["job_count"] == 2 and wf["last_run_id"] is None
    assert [w["name"] for w in c.get("/api/workflows").json()] == ["pipe"]
    assert c.get(f"/api/workflows/{wf['workflow_id']}").json()["yaml"] == PIPE

    changed = PIPE.replace("pipe", "pipe2")
    r = c.put(f"/api/workflows/{wf['workflow_id']}", json={"yaml": changed})
    assert r.status_code == 200 and r.json()["name"] == "pipe2"

    assert c.delete(f"/api/workflows/{wf['workflow_id']}").status_code == 204
    assert c.get("/api/workflows").json() == []


def test_invalid_yaml_is_rejected_and_not_saved(env):
    _, c, _, _ = env
    r = c.post("/api/workflows", json={"yaml": "name: x\njobs: {}\n"})
    assert r.status_code == 422 and "jobs" in r.json()["detail"]["errors"][0]
    assert c.get("/api/workflows").json() == []


def test_duplicate_name_is_409_on_create_and_update(env):
    _, c, _, _ = env
    save(c)
    assert c.post("/api/workflows", json={"yaml": PIPE}).status_code == 409
    other = save(c, HELLO)
    r = c.put(f"/api/workflows/{other['workflow_id']}", json={"yaml": PIPE})
    assert r.status_code == 409


def test_unknown_workflow_is_404(env):
    _, c, _, _ = env
    assert c.get("/api/workflows/nope").status_code == 404
    assert c.put("/api/workflows/nope", json={"yaml": PIPE}).status_code == 404
    assert c.delete("/api/workflows/nope").status_code == 404
    assert start(c, "nope").status_code == 404


def test_cannot_edit_or_delete_while_a_run_is_active(env):
    _, c, _, _ = env
    wid = save(c)["workflow_id"]
    assert start(c, wid).status_code == 202
    assert c.put(f"/api/workflows/{wid}", json={"yaml": PIPE}).status_code == 409
    assert c.delete(f"/api/workflows/{wid}").status_code == 409
    assert c.get(f"/api/workflows/{wid}").json()["has_running_run"] is True


def test_deleting_a_workflow_keeps_its_run_history(env):
    store, c, _, _ = env
    wid = save(c)["workflow_id"]
    run_id = start(c, wid).json()["run_id"]
    store.run_finished(run_id, "SUCCESS")
    assert c.delete(f"/api/workflows/{wid}").status_code == 204
    assert c.get(f"/api/runs/{run_id}").status_code == 200


# ---------- starting runs ----------

def test_start_creates_the_run_before_launching(env):
    store, c, launcher, tmp = env
    wid = save(c)["workflow_id"]
    r = start(c, wid, max_concurrency=2)
    assert r.status_code == 202
    run_id = r.json()["run_id"]
    assert launcher.started == [run_id]

    d = c.get(f"/api/runs/{run_id}").json()                 # no 404 race
    assert d["status"] == "RUNNING" and d["max_concurrency"] == 2
    assert {j["state"] for j in d["jobs"]} == {"PENDING"}
    assert not d["looks_crashed"] and d["can_cancel"]
    assert (tmp / run_id / "workspace").is_dir()
    assert store.get_run(run_id)["workflow_yaml"] == PIPE    # snapshot saved


def test_start_with_no_body_uses_defaults(env):
    _, c, _, _ = env
    wid = save(c)["workflow_id"]
    run_id = c.post(f"/api/workflows/{wid}/runs").json()["run_id"]
    assert c.get(f"/api/runs/{run_id}").json()["max_concurrency"] == 4


def test_input_files_land_in_workspace_and_inputs_folder(env):
    _, c, _, tmp = env
    wid = save(c)["workflow_id"]
    run_id = start(c, wid, inputs=[{"name": "orders.csv", "content": "a,b\n1,2\n"}]
                   ).json()["run_id"]
    assert (tmp / run_id / "workspace" / "orders.csv").read_text() == "a,b\n1,2\n"
    assert (tmp / run_id / "inputs" / "orders.csv").exists()


@pytest.mark.parametrize("bad_name", ["../evil", "a/b", "a\\b", ".hidden", "", "x" * 101,
                                      "with space.csv"])
def test_unsafe_input_names_are_rejected(env, bad_name):
    _, c, launcher, _ = env
    wid = save(c)["workflow_id"]
    r = start(c, wid, inputs=[{"name": bad_name, "content": "x"}])
    assert r.status_code == 422 and launcher.started == []


def test_input_limits(env):
    _, c, _, _ = env
    wid = save(c)["workflow_id"]
    dup = [{"name": "a.csv", "content": "1"}, {"name": "a.csv", "content": "2"}]
    assert start(c, wid, inputs=dup).status_code == 422
    many = [{"name": f"f{i}.csv", "content": "x"} for i in range(11)]
    assert start(c, wid, inputs=many).status_code == 422
    huge = [{"name": "big.csv", "content": "x" * 5_000_001}]
    assert start(c, wid, inputs=huge).status_code == 422


@pytest.mark.parametrize("n", [0, 9])
def test_concurrency_bounds(env, n):
    _, c, _, _ = env
    wid = save(c)["workflow_id"]
    assert start(c, wid, max_concurrency=n).status_code == 422


def test_cap_on_active_runs(env):
    store, c, launcher, _ = env
    wid = save(c)["workflow_id"]
    for _ in range(3):
        assert start(c, wid).status_code == 202
    assert start(c, wid).status_code == 429
    assert len(launcher.started) == 3


def test_crashed_runs_do_not_count_toward_the_cap(env):
    store, c, _, _ = env
    wid = save(c)["workflow_id"]
    for i in range(3):
        make_crashed(store, f"dead{i}")
    assert start(c, wid).status_code == 202


def test_failed_launch_leaves_a_truthful_record(tmp_path):
    store = StateStore(tmp_path / "miniflow.db")
    c = TestClient(create_app(str(tmp_path), launcher=FakeLauncher(fail=True)))
    wid = save(c)["workflow_id"]
    r = start(c, wid)
    assert r.status_code == 500
    run = store.list_runs(1)[0]
    assert run["status"] == "FAILED"
    assert {j["state"] for j in store.get_jobs(run["run_id"])} == {"CANCELLED"}


def test_saved_workflow_that_no_longer_validates_is_422(env):
    store, c, launcher, _ = env
    store.create_workflow("broken", "name: broken\njobs: {}\n")
    wid = store.get_workflow_by_name("broken")["workflow_id"]
    assert start(c, wid).status_code == 422 and launcher.started == []


# ---------- cancel ----------

def test_cancel_sets_the_flag_for_the_engine(env):
    store, c, _, _ = env
    run_id = start(c, save(c)["workflow_id"]).json()["run_id"]
    r = c.post(f"/api/runs/{run_id}/cancel")
    assert r.status_code == 200 and r.json()["ok"]
    assert store.is_cancel_requested(run_id)
    again = c.post(f"/api/runs/{run_id}/cancel")
    assert again.status_code == 200 and "already" in again.json()["message"]


def test_cancel_finished_run_is_too_late(env):
    store, c, _, _ = env
    run_id = start(c, save(c)["workflow_id"]).json()["run_id"]
    store.run_finished(run_id, "SUCCESS")
    r = c.post(f"/api/runs/{run_id}/cancel")
    assert r.status_code == 409 and "too late" in r.json()["detail"]
    assert not store.is_cancel_requested(run_id)


def test_cancel_crashed_run_points_to_recover(env):
    store, c, _, _ = env
    make_crashed(store)
    r = c.post("/api/runs/dead/cancel")
    assert r.status_code == 409 and "Recover" in r.json()["detail"]


def test_cancel_unknown_run(env):
    _, c, _, _ = env
    assert c.post("/api/runs/nope/cancel").status_code == 404


# ---------- recover ----------

def test_recover_launches_recovery_for_a_crashed_run(env):
    store, c, launcher, _ = env
    make_crashed(store)
    r = c.post("/api/runs/dead/recover")
    assert r.status_code == 202 and launcher.recovered == ["dead"]


def test_double_clicking_recover_launches_once(env):
    store, c, launcher, _ = env
    make_crashed(store)
    assert c.post("/api/runs/dead/recover").status_code == 202
    assert c.post("/api/runs/dead/recover").status_code == 409
    assert launcher.recovered == ["dead"]


def test_recover_refuses_live_finished_and_unknown_runs(env):
    store, c, launcher, _ = env
    run_id = start(c, save(c)["workflow_id"]).json()["run_id"]     # alive
    assert c.post(f"/api/runs/{run_id}/recover").status_code == 409
    store.run_finished(run_id, "FAILED")                           # finished
    assert c.post(f"/api/runs/{run_id}/recover").status_code == 409
    assert c.post("/api/runs/nope/recover").status_code == 404
    assert launcher.recovered == []


# ---------- re-run ----------

def test_rerun_makes_a_new_run_from_the_snapshot_and_inputs(env):
    store, c, launcher, tmp = env
    wid = save(c)["workflow_id"]
    first = start(c, wid, inputs=[{"name": "orders.csv", "content": "data"}]).json()["run_id"]
    store.run_finished(first, "FAILED")
    c.put(f"/api/workflows/{wid}", json={"yaml": PIPE.replace("echo", "ls")})   # edit later

    second = c.post(f"/api/runs/{first}/rerun").json()["run_id"]
    assert second != first and launcher.started == [first, second]
    assert store.get_run(second)["workflow_yaml"] == PIPE          # the OLD snapshot
    assert (tmp / second / "workspace" / "orders.csv").read_text() == "data"
    assert store.get_run(first)["status"] == "FAILED"              # history untouched


def test_rerun_of_an_active_run_is_refused(env):
    _, c, _, _ = env
    run_id = start(c, save(c)["workflow_id"]).json()["run_id"]
    assert c.post(f"/api/runs/{run_id}/rerun").status_code == 409
    assert c.post("/api/runs/nope/rerun").status_code == 404


# ---------- the execute command's safety checks ----------

def test_execute_refuses_unknown_or_already_started_runs(tmp_path):
    runner = CliRunner()
    assert runner.invoke(cli_app, ["execute", "nope", "--runs-dir", str(tmp_path)]).exit_code == 1
    store = StateStore(tmp_path / "miniflow.db")
    wf = parse_workflow(PIPE)
    store.create_run("r1", wf.name, PIPE, str(tmp_path), list(wf.jobs), 4)
    store.job_started("r1", "prepare")
    res = runner.invoke(cli_app, ["execute", "r1", "--runs-dir", str(tmp_path)])
    assert res.exit_code == 1 and "already started" in res.output


def test_subprocess_launcher_builds_the_right_command(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: calls.append((cmd, kw)))
    SubprocessLauncher(str(tmp_path)).start("r1")
    SubprocessLauncher(str(tmp_path)).recover("r1")
    start_cmd, recover_cmd = calls[0][0], calls[1][0]
    assert start_cmd[1:5] == ["-m", "miniflow", "execute", "r1"]
    assert recover_cmd[1:5] == ["-m", "miniflow", "recover", "r1"]
    assert "--runs-dir" in start_cmd
    assert (tmp_path / "r1" / "engine.log").exists()


# ---------- guarantees ----------

def test_history_cannot_be_edited_through_the_api(env):
    _, c, _, _ = env
    for route in c.app.routes:
        path = getattr(route, "path", "")
        methods = getattr(route, "methods", set()) or set()
        if path.startswith("/api/runs"):
            assert methods <= {"GET", "POST"}, (path, methods)
    assert c.delete("/api/runs/anything").status_code == 405
    assert c.put("/api/runs/anything", json={}).status_code == 405


def test_the_api_still_never_imports_the_container_layer():
    code = ("import sys, miniflow.api.app\n"
            "bad = [m for m in sys.modules if m == 'docker' or m.startswith('docker.')"
            " or m == 'miniflow.docker_executor' or m == 'miniflow.cli']\n"
            "sys.exit(1 if bad else 0)")
    assert subprocess.run(["python", "-c", code]).returncode == 0
    for f in (Path(__file__).resolve().parent.parent / "miniflow" / "api").glob("*.py"):
        assert "docker" not in f.read_text().lower(), f.name


# ---------- real engine, real containers ----------

def docker_available() -> bool:
    try:
        docker.from_env().ping()
        return True
    except Exception:
        return False


@pytest.mark.docker
@pytest.mark.skipif(not docker_available(), reason="Docker not running")
def test_real_start_runs_the_workflow_to_success(tmp_path):
    c = TestClient(create_app(str(tmp_path)))               # the real SubprocessLauncher
    wid = save(c, HELLO)["workflow_id"]
    run_id = start(c, wid).json()["run_id"]
    deadline = time.monotonic() + 120
    status = "RUNNING"
    while status == "RUNNING" and time.monotonic() < deadline:
        time.sleep(1)
        status = c.get(f"/api/runs/{run_id}").json()["status"]
    assert status == "SUCCESS", (tmp_path / run_id / "engine.log").read_text()
    attempts = c.get(f"/api/runs/{run_id}/jobs/greet/attempts").json()
    assert attempts[0]["stdout"].strip() == "hi"