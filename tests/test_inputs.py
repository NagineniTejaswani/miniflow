import pytest

from miniflow.inputs import (Provided, describe_previous, load_previous, materialize_inputs,
                             merge_previous, resolve_inputs)
from miniflow.parser import WorkflowError, parse_workflow

INPUT_WF = """
name: orders
inputs:
  orders:
    type: file
    filename: orders.csv
    accept: [".csv"]
    description: Daily export
  prices:
    type: file
    filename: prices.json
    required: false
    accept: [".json"]
  extra:
    type: files
    required: false
    accept: [".csv"]
    max_files: 2
  region:
    type: text
    required: false
    default: EU
jobs:
  validate: {image: alpine:3.20, command: [echo]}
"""
SPECS = parse_workflow(INPUT_WF).inputs
OK = Provided([("o.csv", "a,b\n1,2\n")])


def resolve(values=None, extras=None):
    return resolve_inputs(SPECS, values or {}, extras or [])


def wf(block):
    return f"name: t\ninputs:\n{block}jobs:\n  a: {{image: alpine:3.20, command: [echo]}}\n"


# ---------- parser rules ----------

def test_inputs_are_optional_and_old_workflows_are_unchanged():
    assert parse_workflow("name: t\njobs:\n  a: {image: alpine:3.20, command: [echo]}\n").inputs == {}


def test_declared_inputs_load_with_defaults():
    assert SPECS["orders"].required is True and SPECS["prices"].required is False
    assert SPECS["region"].default == "EU" and SPECS["extra"].max_files == 2


BAD = {
    "file without filename": "  x:\n    type: file\n",
    "unsafe filename": "  x:\n    type: file\n    filename: ../etc\n",
    "filename on text": "  x:\n    type: text\n    filename: a.txt\n",
    "filename on files": "  x:\n    type: files\n    filename: a.csv\n",
    "unknown type": "  x:\n    type: folder\n",
    "accept without dot": "  x:\n    type: file\n    filename: a.csv\n    accept: [csv]\n",
    "accept contradicts filename": "  x:\n    type: file\n    filename: a.csv\n    accept: ['.json']\n",
    "default on file": "  x:\n    type: file\n    filename: a.csv\n    default: hi\n",
    "max_files on file": "  x:\n    type: file\n    filename: a.csv\n    max_files: 3\n",
    "max_files too big": "  x:\n    type: files\n    max_files: 99\n",
    "accept on text": "  x:\n    type: text\n    accept: ['.csv']\n",
    "bad id": "  1bad:\n    type: text\n",
    "same filename twice": "  a:\n    type: file\n    filename: d.csv\n  b:\n    type: file\n    filename: D.csv\n",
    "text clashes with file": "  region:\n    type: text\n  other:\n    type: file\n    filename: region.txt\n",
    "unknown field": "  x:\n    type: text\n    colour: red\n",
    "duplicate id": "  x:\n    type: text\n  x:\n    type: text\n",
    "inputs is a list": "  - a\n",
}


@pytest.mark.parametrize("case", list(BAD))
def test_invalid_input_declarations_are_rejected(case):
    with pytest.raises(WorkflowError):
        parse_workflow(wf(BAD[case]))


# ---------- the gate ----------

def test_missing_required_file_is_reported():
    _, problems = resolve()
    assert problems == ["orders: a file is required (saved as orders.csv)"]


def test_file_is_saved_under_its_declared_name():
    res, problems = resolve({"orders": Provided([("orders-2026-03-01.csv", "x,y\n1,2\n")])})
    assert problems == []
    assert res.files == {"orders.csv": "x,y\n1,2\n", "region.txt": "EU"}
    assert res.manifest["values"]["orders"] == {"files": ["orders.csv"], "text": None}


def test_optional_inputs_may_be_skipped_and_text_default_is_used():
    res, problems = resolve({"orders": OK})
    assert problems == [] and "prices.json" not in res.files and res.files["region.txt"] == "EU"


def test_text_value_overrides_default():
    res, _ = resolve({"orders": OK, "region": Provided(text="US")})
    assert res.files["region.txt"] == "US"


@pytest.mark.parametrize("values,fragment", [
    ({"orders": Provided([("o.json", "x")])}, "must be .csv"),
    ({"orders": Provided([("o.csv", "")])}, "is empty"),
    ({"orders": Provided([("o.csv", "a\x00b")])}, "binary"),
    ({"orders": Provided([("a.csv", "x"), ("b.csv", "y")])}, "exactly one"),
    ({"orders": OK, "ghost": Provided([("g.csv", "x")])}, "unknown input 'ghost'"),
    ({"orders": OK, "extra": Provided([("bad name.csv", "x")])}, "not a safe file name"),
    ({"orders": OK, "extra": Provided([("a.csv", "x"), ("a.csv", "y")])}, "already used"),
    ({"orders": OK, "extra": Provided([(f"f{i}.csv", "x") for i in range(3)])}, "at most 2"),
    ({"orders": OK, "extra": Provided([("a.txt", "x")])}, "must be .csv"),
    ({"orders": OK, "region": Provided(text="x" * 10_001)}, "too long"),
])
def test_bad_values_are_refused(values, fragment):
    _, problems = resolve(values)
    assert any(fragment in p for p in problems), problems


def test_every_problem_is_reported_at_once():
    _, problems = resolve({"ghost": OK, "extra": Provided([("bad name.csv", "x")])})
    assert len(problems) == 3                      # missing orders, unknown ghost, unsafe name


def test_additional_files_cannot_overwrite_declared_names():
    _, problems = resolve({"orders": OK}, [("orders.csv", "evil")])
    assert any("already used by input 'orders'" in p for p in problems)
    _, problems = resolve({"orders": OK}, [("region.txt", "evil")])
    assert any("already used" in p for p in problems)


def test_additional_files_are_accepted_when_safe():
    res, problems = resolve({"orders": OK}, [("notes.md", "hi")])
    assert problems == [] and res.manifest["extras"] == ["notes.md"]


def test_total_size_limit():
    big = [(f"f{i}.csv", "x" * 1_000_000) for i in range(6)]
    _, problems = resolve({"orders": OK}, big)
    assert any("5 MB" in p for p in problems)


def test_workflow_without_inputs_accepts_only_additional_files():
    res, problems = resolve_inputs({}, {}, [("a.csv", "x")])
    assert problems == [] and res.files == {"a.csv": "x"}
    _, problems = resolve_inputs({}, {"orders": OK}, [])
    assert problems == ["unknown input 'orders'"]


# ---------- remembered inputs (for Re-run) ----------

def test_roundtrip_and_reuse(tmp_path):
    res, _ = resolve({"orders": Provided([("day1.csv", "a,b\n1,2\n")]),
                      "region": Provided(text="US")}, [("notes.md", "hi")])
    ws = tmp_path / "workspace"
    ws.mkdir()
    materialize_inputs(tmp_path, ws, res)
    assert (ws / "orders.csv").read_text() == "a,b\n1,2\n"
    assert (tmp_path / "inputs" / "region.txt").read_text() == "US"

    prev_values, prev_extras = load_previous(tmp_path)
    assert prev_values["region"].text == "US" and prev_extras == [("notes.md", "hi")]
    merged, extras = merge_previous(SPECS, prev_values, prev_extras, {}, [])
    again, problems = resolve_inputs(SPECS, merged, extras)
    assert problems == [] and again.files == res.files

    summary = describe_previous(tmp_path)
    assert summary["values"]["orders"]["files"] == [{"name": "orders.csv", "size": 8}]
    assert summary["values"]["region"]["text"] == "US"


def test_new_value_replaces_old_and_removed_inputs_are_dropped(tmp_path):
    prev = {"orders": Provided([("orders.csv", "old,data\n")]), "gone": Provided(text="x")}
    merged, _ = merge_previous(SPECS, prev, [], {"orders": Provided([("n.csv", "new,data\n")])}, [])
    assert merged["orders"].files == [("n.csv", "new,data\n")] and "gone" not in merged


def test_runs_from_before_this_phase_have_no_manifest(tmp_path):
    (tmp_path / "inputs").mkdir()
    (tmp_path / "inputs" / "orders.csv").write_text("a,b\n", encoding="utf-8", newline="\n")
    values, extras = load_previous(tmp_path)
    assert values == {} and extras == [("orders.csv", "a,b\n")]


def test_tampered_manifest_cannot_escape_the_inputs_folder(tmp_path):
    (tmp_path / "inputs").mkdir()
    (tmp_path / "secret.txt").write_text("secret")
    (tmp_path / "inputs.json").write_text(
        '{"values": {"orders": {"files": ["../secret.txt"], "text": null}}, "extras": ["../secret.txt"]}')
    values, extras = load_previous(tmp_path)
    assert values["orders"].files == [] and extras == []

def test_empty_additional_files_are_refused():
    _, problems = resolve({"orders": OK}, [("notes.md", ""), ("blank.txt", "  \n")])
    assert "additional file: 'notes.md' is empty" in problems
    assert "additional file: 'blank.txt' is empty" in problems


def test_additional_files_still_have_no_accept_check():
    # .md matches no input's `accept`, and it is still allowed
    res, problems = resolve({"orders": OK}, [("notes.md", "hi")])
    assert problems == [] and res.files["notes.md"] == "hi"


def test_empty_additional_file_is_reported_together_with_other_problems():
    _, problems = resolve({}, [("notes.md", "")])     # orders is also missing
    assert len(problems) == 2