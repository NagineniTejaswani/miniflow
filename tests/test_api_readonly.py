import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from miniflow.api.app import create_app
from miniflow.executor import FailureKind, FakeExecutor, JobResult
from miniflow.models import JobState
from miniflow.parser import parse_workflow
from miniflow.scheduler import Scheduler
from miniflow.storage import StateStore

ROOT = Path(__file__).resolve().parent.parent

PIPE = """
name: pipe
jobs:
  prepare: {image: alpine:3.20, command: [echo]}
  test_a:
    needs: [prepare]
    image: alpine:3.20
    command: [echo]
    retry: {max_attempts: 2, delay: 0.01, backoff: 1}
  test_b: {needs: [prepare], image: alpine:3.20, command: [echo]}
  report: {needs: [test_a, test_b], image: alpine:3.20, command: [echo]}
"""


@pytest.fixture
def env(tmp_path):
    store = StateStore(tmp_path / "miniflow.db")
    client = TestClient(create_app(str(tmp_path)))
    return store, client


def seed(store, run_id, text=PIPE, fail=()):
    wf = parse_workflow(text)
    store.create_run(run_id, wf.name, text, "/secret/host/path", list(wf.jobs), 4)
    Scheduler.from_workflow(wf, recorder=store.recorder(run_id)).run(
        FakeExecutor(fail=set(fail)))


def seed_crashed(store, run_id):
    wf = parse_workflow(PIPE)
    store.create_run(run_id, wf.name, PIPE, "/secret/host/path", list(wf.jobs), 4)
    store.job_started(run_id, "prepare")
    with store.conn:
        store.conn.execute("UPDATE runs SET heartbeat_at=0 WHERE run_id=?", (run_id,))


# ---------- health and CORS ----------

def test_health(env):
    _, c = env
    assert c.get("/api/health").json() == {"status": "ok"}


def test_cors_allows_only_our_frontend(env):
    _, c = env
    ok = c.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert ok.headers["access-control-allow-origin"] == "http://localhost:5173"
    bad = c.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in bad.headers


# ---------- validate ----------

def test_validate_good_workflow_returns_graph(env):
    _, c = env
    r = c.post("/api/workflows/validate", json={"yaml": PIPE})
    body = r.json()
    assert r.status_code == 200 and body["valid"] and body["name"] == "pipe"
    report = next(j for j in body["jobs"] if j["id"] == "report")
    assert report["needs"] == ["test_a", "test_b"]
    assert next(j for j in body["jobs"] if j["id"] == "test_a")["max_attempts"] == 2


@pytest.mark.parametrize("text,expected", [
    ("", "mapping"),
    ("name: x\njobs: {}\n", "jobs"),
    ("name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], needs: [ghost]}\n", "unknown job 'ghost'"),
    ("name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], needs: [a]}\n", "itself"),
    ("name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], needs: [b]}\n"
     "  b: {image: alpine:3.20, command: [echo], needs: [a]}\n", "Cycle"),
    ("name: x\njobs:\n  a: {image: alpine:3.20, command: [echo]}\n"
     "  a: {image: alpine:3.20, command: [echo]}\n", "Duplicate key 'a'"),
    ("name: x\njobs:\n  a: {image: alpine:3.20, command: echo hi}\n", "command"),
    ("name: x\njobs: !!python/object/apply:os.getcwd []\n", ""),
])
def test_validate_bad_workflow_is_a_normal_response(env, text, expected):
    _, c = env
    r = c.post("/api/workflows/validate", json={"yaml": text})
    body = r.json()
    assert r.status_code == 200 and body["valid"] is False and body["jobs"] == []
    assert expected in body["errors"][0]


def test_validate_rejects_oversized_input(env):
    _, c = env
    r = c.post("/api/workflows/validate", json={"yaml": "a" * 300_000})
    assert r.status_code == 422


def test_validate_requires_a_yaml_field(env):
    _, c = env
    assert c.post("/api/workflows/validate", json={}).status_code == 422


def test_validate_creates_nothing_on_disk(tmp_path):
    runs = tmp_path / "never-created"
    c = TestClient(create_app(str(runs)))
    c.post("/api/workflows/validate", json={"yaml": PIPE})
    assert not runs.exists()


# ---------- runs list ----------

def test_empty_install_has_empty_lists(env):
    _, c = env
    assert c.get("/api/runs").json() == {"items": [], "total": 0, "limit": 50, "offset": 0}
    d = c.get("/api/dashboard").json()
    assert d["totals"] == {} and d["recent"] == [] and d["needs_attention"] == []


def test_list_is_newest_first_with_paging(env):
    store, c = env
    for i in range(5):
        seed(store, f"r{i}")
    page = c.get("/api/runs?limit=2&offset=2").json()
    assert page["total"] == 5 and len(page["items"]) == 2
    assert [r["run_id"] for r in c.get("/api/runs").json()["items"]][:2] == ["r4", "r3"]
    assert [r["run_id"] for r in page["items"]] == ["r2", "r1"]


def test_filter_by_status_and_workflow(env):
    store, c = env
    seed(store, "good")
    seed(store, "bad", fail={"test_a"})
    other = "name: other\njobs:\n  a: {image: alpine:3.20, command: [echo]}\n"
    seed(store, "o1", other)
    assert [r["run_id"] for r in c.get("/api/runs?status=FAILED").json()["items"]] == ["bad"]
    assert c.get("/api/runs?workflow=other").json()["total"] == 1
    assert c.get("/api/runs?status=SUCCESS&workflow=pipe").json()["total"] == 1


@pytest.mark.parametrize("query", ["status=BOGUS", "limit=0", "limit=9999", "offset=-1"])
def test_bad_query_parameters_are_rejected(env, query):
    _, c = env
    assert c.get(f"/api/runs?{query}").status_code == 422


# ---------- run detail ----------

def test_detail_of_a_failed_run(env):
    store, c = env
    seed(store, "r1", fail={"test_a"})
    d = c.get("/api/runs/r1").json()
    assert d["status"] == "FAILED" and d["workflow_name"] == "pipe"
    jobs = {j["job_id"]: j for j in d["jobs"]}
    assert [j["job_id"] for j in d["jobs"]] == ["prepare", "test_a", "test_b", "report"]
    assert jobs["test_a"]["state"] == "FAILED" and jobs["test_a"]["attempts"] == 2
    assert jobs["test_a"]["failure_kind"] == "EXIT_CODE"
    assert jobs["report"]["state"] == "SKIPPED" and jobs["report"]["attempts"] == 0
    assert jobs["report"]["started_at"] is None
    assert jobs["report"]["needs"] == ["test_a", "test_b"]       # graph from the snapshot
    assert jobs["prepare"]["image"] == "alpine:3.20"
    assert d["job_counts"] == {"SUCCESS": 2, "FAILED": 1, "SKIPPED": 1}
    assert jobs["prepare"]["duration_seconds"] is not None
    assert not d["can_cancel"] and not d["can_recover"]


def test_detail_does_not_leak_host_paths(env):
    store, c = env
    seed(store, "r1")
    assert "secret" not in c.get("/api/runs/r1").text


def test_alive_running_run_can_be_cancelled_not_recovered(env):
    store, c = env
    wf = parse_workflow(PIPE)
    store.create_run("live", wf.name, PIPE, "ws", list(wf.jobs), 4)   # fresh heartbeat
    store.job_started("live", "prepare")
    d = c.get("/api/runs/live").json()
    assert d["status"] == "RUNNING" and not d["looks_crashed"]
    assert d["can_cancel"] and not d["can_recover"]
    prep = next(j for j in d["jobs"] if j["job_id"] == "prepare")
    assert prep["state"] == "RUNNING" and prep["duration_seconds"] is not None


def test_crashed_run_can_be_recovered_not_cancelled(env):
    store, c = env
    seed_crashed(store, "dead")
    d = c.get("/api/runs/dead").json()
    assert d["looks_crashed"] and d["can_recover"] and not d["can_cancel"]


def test_cancel_requested_run_cannot_be_cancelled_twice(env):
    store, c = env
    wf = parse_workflow(PIPE)
    store.create_run("r1", wf.name, PIPE, "ws", list(wf.jobs), 4)
    store.request_cancel("r1")
    d = c.get("/api/runs/r1").json()
    assert d["cancel_requested"] and not d["can_cancel"]


def test_unknown_run_is_404(env):
    _, c = env
    assert c.get("/api/runs/nope").status_code == 404


def test_run_with_unreadable_snapshot_still_shows_states(env):
    store, c = env
    store.create_run("old", "old", "this: [is not a workflow", "ws", ["a"], 1)
    d = c.get("/api/runs/old").json()
    assert d["jobs"][0]["state"] == "PENDING" and d["jobs"][0]["needs"] == []


# ---------- attempts ----------

def test_attempts_include_logs_for_each_try(env):
    store, c = env
    wf = parse_workflow(PIPE)
    store.create_run("r1", wf.name, PIPE, "ws", list(wf.jobs), 4)
    store.job_started("r1", "test_a")
    store.attempt_failed("r1", "test_a", JobResult(
        False, exit_code=1, kind=FailureKind.EXIT_CODE,
        stdout="try one", stderr="boom", message="exit code 1"))
    store.job_started("r1", "test_a")
    store.job_finished("r1", "test_a", JobState.SUCCESS,
                       JobResult(True, exit_code=0, stdout="try two"), [])
    rows = c.get("/api/runs/r1/jobs/test_a/attempts").json()
    assert [a["attempt_no"] for a in rows] == [1, 2]
    assert rows[0]["status"] == "FAILED" and rows[0]["stderr"] == "boom"
    assert rows[1]["status"] == "SUCCESS" and rows[1]["stdout"] == "try two"
    assert rows[0]["duration_seconds"] is not None


def test_job_that_never_ran_has_empty_attempts(env):
    store, c = env
    seed(store, "r1", fail={"test_a"})
    r = c.get("/api/runs/r1/jobs/report/attempts")
    assert r.status_code == 200 and r.json() == []


def test_attempts_unknown_run_or_job_is_404(env):
    store, c = env
    seed(store, "r1")
    assert c.get("/api/runs/nope/jobs/prepare/attempts").status_code == 404
    assert c.get("/api/runs/r1/jobs/ghost/attempts").status_code == 404


# ---------- dashboard ----------

def test_dashboard_counts_and_attention(env):
    store, c = env
    seed(store, "ok1")
    seed(store, "ok2")
    seed(store, "bad", fail={"test_a"})
    seed_crashed(store, "dead")
    wf = parse_workflow(PIPE)
    store.create_run("mystery", wf.name, PIPE, "ws", list(wf.jobs), 4)
    store.job_started("mystery", "prepare")
    store.attempt_failed("mystery", "prepare", JobResult(
        False, kind=FailureKind.UNKNOWN_OUTCOME, message="unknown"))
    store.run_finished("mystery", "FAILED")

    d = c.get("/api/dashboard").json()
    assert d["totals"]["SUCCESS"] == 2 and d["totals"]["RUNNING"] == 1
    assert d["running"] == 1 and d["failed_last_24h"] == 2
    assert len(d["recent"]) == 5
    reasons = {a["run"]["run_id"]: a["reason"] for a in d["needs_attention"]}
    assert set(reasons) == {"dead", "mystery"}
    assert "Recover" in reasons["dead"] and "manually" in reasons["mystery"]


# ---------- the guarantees ----------

def table_dump(store):
    return {t: [tuple(r) for r in store.conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2")]
            for t in ("runs", "job_executions", "job_attempts")}


def test_no_endpoint_changes_the_database(env):
    store, c = env
    seed(store, "r1", fail={"test_a"})
    seed_crashed(store, "dead")
    before = table_dump(store)
    for url in ["/api/health", "/api/runs", "/api/runs?status=FAILED", "/api/runs/r1",
                "/api/runs/dead", "/api/runs/r1/jobs/test_a/attempts", "/api/dashboard"]:
        assert c.get(url).status_code == 200
    c.post("/api/workflows/validate", json={"yaml": PIPE})
    assert table_dump(store) == before


def test_api_never_imports_docker_or_the_executor():
    code = ("import sys, miniflow.api.app\n"
            "bad = [m for m in sys.modules if m == 'docker' or m.startswith('docker.')"
            " or m == 'miniflow.docker_executor']\n"
            "sys.exit(1 if bad else 0)")
    assert subprocess.run([sys.executable, "-c", code], cwd=ROOT).returncode == 0
    for f in (ROOT / "miniflow" / "api").glob("*.py"):
        assert "docker" not in f.read_text().lower(), f.name


def test_many_parallel_requests_each_get_their_own_connection(env):
    store, c = env
    seed(store, "r1")
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda _: c.get("/api/runs/r1").status_code, range(40)))
    assert set(codes) == {200}