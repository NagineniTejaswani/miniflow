import time

import pytest
from typer.testing import CliRunner

from miniflow.cli import app
from miniflow.parser import WorkflowError, load_workflow

J = "{image: alpine:3.20, command: [echo]}"

BAD = {
    "empty file": "",
    "top level is a list": "- a\n- b\n",
    "missing name": f"jobs:\n  a: {J}\n",
    "missing jobs": "name: x\n",
    "no jobs": "name: x\njobs: {}\n",
    "job is a number": "name: x\njobs:\n  a: 5\n",
    "job is empty": "name: x\njobs:\n  a:\n",
    "image missing": "name: x\njobs:\n  a: {command: [echo]}\n",
    "image is a number": "name: x\njobs:\n  a: {image: 5, command: [echo]}\n",
    "command is a string": "name: x\njobs:\n  a: {image: alpine:3.20, command: echo hi}\n",
    "command has numbers": "name: x\njobs:\n  a: {image: alpine:3.20, command: [1, 2]}\n",
    "command is empty": "name: x\njobs:\n  a: {image: alpine:3.20, command: []}\n",
    "needs is a string": f"name: x\njobs:\n  a: {{image: alpine:3.20, command: [echo], needs: b}}\n  b: {J}\n",
    "unknown dependency": "name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], needs: [ghost]}\n",
    "self dependency": "name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], needs: [a]}\n",
    "three-job cycle": (
        "name: x\njobs:\n"
        "  a: {image: alpine:3.20, command: [echo], needs: [c]}\n"
        "  b: {image: alpine:3.20, command: [echo], needs: [a]}\n"
        "  c: {image: alpine:3.20, command: [echo], needs: [b]}\n"),
    "unknown field": "name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], imagee: typo}\n",
    "timeout zero": "name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], timeout: 0}\n",
    "timeout huge": "name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], timeout: 99999}\n",
    "timeout fraction": "name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], timeout: 1.5}\n",
    "timeout text": "name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], timeout: soon}\n",
    "retry attempts zero": "name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], retry: {max_attempts: 0}}\n",
    "retry attempts too high": "name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], retry: {max_attempts: 11}}\n",
    "retry unknown kind": "name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], retry: {retry_on: [BOGUS]}}\n",
    "retry backoff below one": "name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], retry: {backoff: 0.5}}\n",
    "grace period too long": "name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], grace_period: 999}\n",
    "idempotent not a boolean": "name: x\njobs:\n  a: {image: alpine:3.20, command: [echo], idempotent: maybe}\n",
    "tab indentation": "name: x\njobs:\n\ta: 1\n",
    "unclosed bracket": "name: x\njobs:\n  a: {image: alpine:3.20, command: [echo\n",
    "duplicate job": f"name: x\njobs:\n  a: {J}\n  a: {J}\n",
    "duplicate top-level key": f"name: x\nname: y\njobs:\n  a: {J}\n",
    "python object tag (code execution)": "name: x\njobs: !!python/object/apply:os.getcwd []\n",
    "null byte": "name: x\x00\njobs: {}\n",
}


@pytest.mark.parametrize("case", list(BAD))
def test_invalid_workflow_is_rejected_cleanly(case, tmp_path):
    p = tmp_path / "wf.yaml"
    p.write_text(BAD[case], encoding="utf-8")
    with pytest.raises(WorkflowError):
        load_workflow(str(p))


# ---------- unreadable input ----------

def test_missing_file(tmp_path):
    with pytest.raises(WorkflowError):
        load_workflow(str(tmp_path / "nope.yaml"))


def test_directory_instead_of_file(tmp_path):
    with pytest.raises(WorkflowError):
        load_workflow(str(tmp_path))


def test_file_that_is_not_utf8(tmp_path):
    p = tmp_path / "wf.yaml"
    p.write_bytes(b"name: \xff\xfe\n")
    with pytest.raises(WorkflowError):          # Fix 1: was a raw UnicodeDecodeError
        load_workflow(str(p))


# ---------- limits are not over-strict, and scale is fine ----------

def test_boundary_values_are_accepted(tmp_path):
    p = tmp_path / "wf.yaml"
    p.write_text("""
name: edge
jobs:
  a:
    image: alpine:3.20
    command: [echo]
    timeout: 3600
    grace_period: 30
    retry: {max_attempts: 10, delay: 300, backoff: 10, max_delay: 3600}
""")
    assert load_workflow(str(p)).jobs["a"].retry.max_attempts == 10


def chain_yaml(n, close_cycle=False):
    lines = ["name: big", "jobs:"]
    for i in range(n):
        lines += [f"  j{i}:", "    image: alpine:3.20", "    command: [echo]"]
        needs = ([f"j{i-1}"] if i else []) + ([f"j{n-1}"] if close_cycle and i == 0 else [])
        if needs:
            lines.append(f"    needs: [{', '.join(needs)}]")
    return "\n".join(lines) + "\n"


def test_long_chain_validates_quickly(tmp_path):
    p = tmp_path / "wf.yaml"
    p.write_text(chain_yaml(1000))
    t = time.monotonic()
    assert len(load_workflow(str(p)).jobs) == 1000
    assert time.monotonic() - t < 10


def test_cycle_hidden_in_a_long_chain_is_found(tmp_path):
    p = tmp_path / "wf.yaml"
    p.write_text(chain_yaml(1000, close_cycle=True))
    with pytest.raises(WorkflowError, match="Cycle"):
        load_workflow(str(p))


# ---------- CLI: never a traceback, never a side effect ----------

def test_validate_command_handles_garbage_bytes(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_bytes(b"\xff\xfe\x00\x01")
    res = CliRunner().invoke(app, ["validate", str(p)])
    assert res.exit_code == 1
    assert isinstance(res.exception, SystemExit)        # a clean exit, not a crash


def test_run_rejects_invalid_workflow_before_touching_anything(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text("name: x\njobs: {}\n")
    runs = tmp_path / "runs"
    res = CliRunner().invoke(app, ["run", str(p), "--runs-dir", str(runs)])
    assert res.exit_code == 1
    assert not runs.exists()                            # no folder, no database