import pytest
from fastapi.testclient import TestClient

from miniflow.api.app import create_app
from miniflow.storage import StateStore
from tests.test_inputs import INPUT_WF

HELLO = "name: hello\njobs:\n  greet: {image: alpine:3.20, command: [echo]}\n"
CSV = "a,b\n1,2\n"


class FakeLauncher:
    def __init__(self):
        self.started = []

    def start(self, run_id):
        self.started.append(run_id)

    def recover(self, run_id):
        pass


@pytest.fixture
def env(tmp_path):
    store = StateStore(tmp_path / "miniflow.db")
    launcher = FakeLauncher()
    return store, TestClient(create_app(str(tmp_path), launcher=launcher)), launcher, tmp_path


def save(c, text=INPUT_WF):
    r = c.post("/api/workflows", json={"yaml": text})
    assert r.status_code == 201, r.text
    return r.json()["workflow_id"]


def f(name, content=CSV):
    return {"name": name, "content": content}


def start(c, wid, **body):
    return c.post(f"/api/workflows/{wid}/runs", json=body)


def orders(name="orders-2026-03-01.csv", content=CSV):
    return {"orders": {"files": [f(name, content)]}}


def ws(tmp, run_id):
    return tmp / run_id / "workspace"


# ---------- discovery ----------

def test_validate_and_summary_describe_the_inputs(env):
    _, c, _, _ = env
    v = c.post("/api/workflows/validate", json={"yaml": INPUT_WF}).json()
    assert v["valid"] and [i["id"] for i in v["inputs"]] == ["orders", "prices", "extra", "region"]
    orders_info = v["inputs"][0]
    assert orders_info["filename"] == "orders.csv" and orders_info["required"] is True
    assert v["inputs"][3]["filename"] == "region.txt" and v["inputs"][3]["default"] == "EU"
    wid = save(c)
    assert c.get("/api/workflows").json()[0]["inputs"][0]["id"] == "orders"
    assert c.get(f"/api/workflows/{wid}").json()["inputs"][0]["type"] == "file"


def test_workflows_without_inputs_are_unchanged(env):
    _, c, launcher, _ = env
    wid = save(c, HELLO)
    assert c.get(f"/api/workflows/{wid}").json()["inputs"] == []
    assert start(c, wid).status_code == 202 and len(launcher.started) == 1


def test_invalid_input_block_is_a_normal_validation_error(env):
    _, c, _, _ = env
    bad = "name: x\ninputs:\n  a:\n    type: file\njobs:\n  j: {image: alpine:3.20, command: [echo]}\n"
    v = c.post("/api/workflows/validate", json={"yaml": bad}).json()
    assert v["valid"] is False and "filename" in v["errors"][0]
    assert c.post("/api/workflows", json={"yaml": bad}).status_code == 422


# ---------- the gate ----------

def test_missing_required_input_is_refused_before_anything_exists(env):
    store, c, launcher, tmp = env
    wid = save(c)
    r = start(c, wid)
    assert r.status_code == 422
    errors = r.json()["detail"]["errors"]
    assert len(errors) == 1 and "orders" in errors[0]
    assert store.count_runs() == 0 and launcher.started == []
    assert [p for p in tmp.iterdir() if p.is_dir()] == []          # no run folder either


def test_a_refused_start_does_not_use_a_slot(env):
    _, c, launcher, _ = env
    wid = save(c)
    for _ in range(5):
        assert start(c, wid).status_code == 422
    assert start(c, wid, values=orders()).status_code == 202       # slots untouched


def test_all_problems_come_back_in_one_response(env):
    _, c, _, _ = env
    wid = save(c)
    r = start(c, wid, values={"ghost": {"files": [f("g.csv")]},
                              "extra": {"files": [f("bad name.csv")]}})
    assert r.status_code == 422 and len(r.json()["detail"]["errors"]) == 3


@pytest.mark.parametrize("values,fragment", [
    ({"orders": {"files": [f("o.json", "{}")]}}, "must be .csv"),
    ({"orders": {"files": [f("o.csv", "")]}}, "empty"),
    ({"orders": {"files": [f("a.csv"), f("b.csv")]}}, "exactly one"),
])
def test_bad_files_are_refused_by_the_backend_even_if_the_ui_missed_it(env, values, fragment):
    _, c, launcher, _ = env
    r = start(c, save(c), values=values)
    assert r.status_code == 422 and fragment in " ".join(r.json()["detail"]["errors"])
    assert launcher.started == []


def test_values_are_saved_under_the_declared_names(env):
    store, c, _, tmp = env
    wid = save(c)
    body = {"values": {**orders(), "extra": {"files": [f("x1.csv"), f("x2.csv")]},
                       "region": {"text": "US"}}}
    run_id = start(c, wid, **body).json()["run_id"]
    w = ws(tmp, run_id)
    assert (w / "orders.csv").read_text() == CSV and not (w / "orders-2026-03-01.csv").exists()
    assert (w / "x1.csv").exists() and (w / "x2.csv").exists()
    assert (w / "region.txt").read_text() == "US"
    assert not (w / "prices.json").exists()                          # optional, skipped


def test_text_default_is_written_when_nothing_is_typed(env):
    _, c, _, tmp = env
    run_id = start(c, save(c), values=orders()).json()["run_id"]
    assert (ws(tmp, run_id) / "region.txt").read_text() == "EU"


def test_additional_files_still_work_and_cannot_overwrite_declared_names(env):
    _, c, _, tmp = env
    wid = save(c)
    run_id = start(c, wid, values=orders(), inputs=[f("notes.md", "hi")]).json()["run_id"]
    assert (ws(tmp, run_id) / "notes.md").read_text() == "hi"
    r = start(c, wid, values=orders(), inputs=[f("orders.csv", "evil")])
    assert r.status_code == 422 and "already used" in r.json()["detail"]["errors"][0]


# ---------- Re-run and reuse go through the same gate ----------

def finished_run(store, c, wid, **body):
    run_id = start(c, wid, **body).json()["run_id"]
    store.run_finished(run_id, "SUCCESS")
    return run_id


def test_rerun_reuses_previous_files_without_a_body(env):
    store, c, _, tmp = env
    wid = save(c)
    first = finished_run(store, c, wid, values={**orders(), "region": {"text": "US"}},
                         max_concurrency=2)
    second = c.post(f"/api/runs/{first}/rerun").json()["run_id"]
    assert second != first
    assert (ws(tmp, second) / "orders.csv").read_text() == CSV
    assert (ws(tmp, second) / "region.txt").read_text() == "US"
    assert store.get_run(second)["max_concurrency"] == 2


def test_rerun_can_replace_one_input_and_keep_the_rest(env):
    store, c, _, tmp = env
    wid = save(c)
    first = finished_run(store, c, wid, values={**orders(), "region": {"text": "US"}})
    body = {"values": orders("new.csv", "x,y\n9,9\n")}
    second = c.post(f"/api/runs/{first}/rerun", json=body).json()["run_id"]
    assert (ws(tmp, second) / "orders.csv").read_text() == "x,y\n9,9\n"
    assert (ws(tmp, second) / "region.txt").read_text() == "US"


def test_rerun_of_an_old_run_without_files_is_refused_not_started(env):
    store, c, launcher, _ = env
    store.create_run("old", "orders", INPUT_WF, "ws", ["validate"], 4)
    store.run_finished("old", "FAILED")
    r = c.post("/api/runs/old/rerun")
    assert r.status_code == 422 and "orders" in r.json()["detail"]["errors"][0]
    assert launcher.started == []


def test_start_can_reuse_inputs_from_an_earlier_run(env):
    store, c, _, tmp = env
    wid = save(c)
    first = finished_run(store, c, wid, values=orders())
    run_id = start(c, wid, reuse_from=first).json()["run_id"]
    assert (ws(tmp, run_id) / "orders.csv").read_text() == CSV


def test_reuse_from_unknown_run_or_bad_id(env):
    _, c, _, _ = env
    wid = save(c)
    assert start(c, wid, values=orders(), reuse_from="nope").status_code == 404
    assert start(c, wid, reuse_from="../../etc").status_code == 422


def test_legacy_rerun_of_an_input_free_workflow_still_works(env):
    store, c, _, tmp = env
    wid = save(c, HELLO)
    first = finished_run(store, c, wid, inputs=[f("orders.csv", "data")])
    second = c.post(f"/api/runs/{first}/rerun").json()["run_id"]
    assert (ws(tmp, second) / "orders.csv").read_text() == "data"


def test_previous_inputs_endpoint_describes_without_contents(env):
    store, c, _, _ = env
    wid = save(c)
    first = finished_run(store, c, wid, values={**orders(), "region": {"text": "US"}},
                         inputs=[f("notes.md", "hello")])
    d = c.get(f"/api/runs/{first}/inputs").json()
    assert d["values"]["orders"]["files"] == [{"name": "orders.csv", "size": len(CSV)}]
    assert d["values"]["region"]["text"] == "US"
    assert d["extras"] == [{"name": "notes.md", "size": 5}]
    assert "a,b" not in c.get(f"/api/runs/{first}/inputs").text
    assert c.get("/api/runs/nope/inputs").status_code == 404


def test_run_detail_exposes_the_declared_inputs_from_its_snapshot(env):
    store, c, _, _ = env
    run_id = start(c, save(c), values=orders()).json()["run_id"]
    assert c.get(f"/api/runs/{run_id}").json()["inputs"][0]["id"] == "orders"

def test_empty_additional_file_is_refused_before_anything_exists(env):
    store, c, launcher, tmp = env
    wid = save(c)
    r = start(c, wid, values=orders(), inputs=[f("notes.md", "")])
    assert r.status_code == 422
    assert "additional file: 'notes.md' is empty" in r.json()["detail"]["errors"]
    assert store.count_runs() == 0 and launcher.started == []
    assert [p for p in tmp.iterdir() if p.is_dir()] == []