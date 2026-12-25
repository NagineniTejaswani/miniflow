import pytest
from fastapi.testclient import TestClient

from miniflow.api.app import create_app
from miniflow.parser import parse_workflow
from miniflow.storage import StateStore

PIPE = """
name: pipe
jobs:
  prepare: {image: alpine:3.20, command: [echo]}
"""
HELLO = "name: hello\njobs:\n  greet: {image: alpine:3.20, command: [echo]}\n"


class FakeLauncher:
    def start(self, run_id): pass
    def recover(self, run_id): pass


@pytest.fixture
def env(tmp_path):
    store = StateStore(tmp_path / "miniflow.db")
    return store, TestClient(create_app(str(tmp_path), launcher=FakeLauncher()))


def save(c, text):
    r = c.post("/api/workflows", json={"yaml": text})
    assert r.status_code == 201, r.text
    return r.json()["workflow_id"]


def start(c, wid):
    r = c.post(f"/api/workflows/{wid}/runs")
    assert r.status_code == 202, r.text
    return r.json()["run_id"]


def summary(c, wid):
    return next(w for w in c.get("/api/workflows").json() if w["workflow_id"] == wid)


def make_crashed(store, run_id="dead"):
    wf = parse_workflow(PIPE)
    store.create_run(run_id, wf.name, PIPE, "ws", list(wf.jobs), 4)
    with store.conn:
        store.conn.execute("UPDATE runs SET heartbeat_at=0 WHERE run_id=?", (run_id,))


def test_new_workflow_has_zero_counts(env):
    _, c = env
    s = summary(c, save(c, PIPE))
    assert (s["active_runs"], s["crashed_runs"], s["total_runs"]) == (0, 0, 0)


def test_clicking_run_twice_shows_two_active(env):
    _, c = env
    wid = save(c, PIPE)
    start(c, wid)
    start(c, wid)
    s = summary(c, wid)
    assert s["active_runs"] == 2 and s["total_runs"] == 2 and s["crashed_runs"] == 0


def test_counts_are_per_workflow(env):
    _, c = env
    pipe, hello = save(c, PIPE), save(c, HELLO)
    start(c, pipe)
    start(c, pipe)
    start(c, hello)
    assert summary(c, pipe)["active_runs"] == 2
    assert summary(c, hello)["active_runs"] == 1


def test_finished_runs_stop_being_active_but_stay_in_total(env):
    store, c = env
    wid = save(c, PIPE)
    first = start(c, wid)
    start(c, wid)
    store.run_finished(first, "SUCCESS")
    s = summary(c, wid)
    assert s["active_runs"] == 1 and s["total_runs"] == 2


def test_crashed_runs_are_counted_separately_not_as_active(env):
    store, c = env
    wid = save(c, PIPE)
    make_crashed(store)
    s = summary(c, wid)
    assert s["active_runs"] == 0 and s["crashed_runs"] == 1 and s["total_runs"] == 1


def test_detail_endpoint_has_the_same_counts(env):
    _, c = env
    wid = save(c, PIPE)
    start(c, wid)
    d = c.get(f"/api/workflows/{wid}").json()
    assert d["active_runs"] == 1 and d["total_runs"] == 1


def test_runs_filter_by_workflow_returns_only_its_runs(env):
    _, c = env
    pipe, hello = save(c, PIPE), save(c, HELLO)
    ids = {start(c, pipe), start(c, pipe)}
    start(c, hello)
    got = c.get("/api/runs?workflow=pipe").json()
    assert {r["run_id"] for r in got["items"]} == ids and got["total"] == 2


def test_limits_endpoint(env):
    _, c = env
    wid = save(c, PIPE)
    start(c, wid)
    assert c.get("/api/limits").json() == {"max_active_runs": 3, "active_runs": 1}


def test_workflow_names_include_saved_and_history_only(env):
    store, c = env
    pipe = save(c, PIPE)
    save(c, HELLO)                                    # saved, never run
    run_id = start(c, pipe)
    store.run_finished(run_id, "SUCCESS")
    c.delete(f"/api/workflows/{pipe}")                # deleted, history remains
    assert c.get("/api/workflow-names").json() == ["hello", "pipe"]


def test_new_endpoints_are_read_only(env):
    _, c = env
    assert c.post("/api/limits").status_code == 405
    assert c.post("/api/workflow-names").status_code == 405