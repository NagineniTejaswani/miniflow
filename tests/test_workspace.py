from pathlib import Path

import pytest
from pydantic import ValidationError

from miniflow.models import Job
from miniflow.workspace import create_run_workspace

ROOT = Path(__file__).resolve().parent.parent


def test_each_run_gets_its_own_folder(tmp_path):
    id1, ws1 = create_run_workspace(str(tmp_path))
    id2, ws2 = create_run_workspace(str(tmp_path))
    assert id1 != id2 and ws1 != ws2


def test_input_is_copied_not_moved(tmp_path):
    src = tmp_path / "orders.csv"
    src.write_text("data")
    _, ws = create_run_workspace(str(tmp_path / "runs"), str(src))
    assert (ws / "orders.csv").read_text() == "data"
    assert src.exists()                       # original untouched


def test_runs_do_not_overwrite_each_other(tmp_path):
    _, ws1 = create_run_workspace(str(tmp_path))
    _, ws2 = create_run_workspace(str(tmp_path))
    (ws1 / "report.txt").write_text("run 1")
    (ws2 / "report.txt").write_text("run 2")
    assert (ws1 / "report.txt").read_text() == "run 1"


def test_existing_run_folder_is_never_reused(tmp_path):
    create_run_workspace(str(tmp_path), run_id="fixed")
    with pytest.raises(FileExistsError):
        create_run_workspace(str(tmp_path), run_id="fixed")


def test_workspace_stays_inside_runs_dir(tmp_path):
    _, ws = create_run_workspace(str(tmp_path))
    assert tmp_path.resolve() in ws.parents




def test_engine_never_mounts_docker_socket():
    text = (ROOT / "miniflow" / "docker_executor.py").read_text()
    assert "docker.sock" not in text