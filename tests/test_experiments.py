from pathlib import Path

import docker
import pytest

from miniflow.docker_executor import DockerJobExecutor
from miniflow.models import JobState
from miniflow.parser import load_workflow
from miniflow.scheduler import Scheduler
from miniflow.workspace import create_run_workspace

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "data" / "sample" / "orders.csv"


def images_built() -> bool:
    try:
        c = docker.from_env()
        for a in ("validate", "revenue", "quantity", "report"):
            c.images.get(f"miniflow-{a}:1")
        return True
    except Exception:
        return False


needs_images = pytest.mark.skipif(not images_built(), reason="images not built")


def run(workflow, tmp_path, input_path=SAMPLE, **kw):
    _, ws = create_run_workspace(str(tmp_path), str(input_path))
    s = Scheduler.from_workflow(load_workflow(workflow), **kw)
    s.run(DockerJobExecutor(workspace=str(ws)))
    return s, ws


@needs_images
def test_revenue_and_quantity_overlap(tmp_path):
    s, _ = run("workflows/orders-slow.yaml", tmp_path)
    assert s.timeline["revenue"].overlaps(s.timeline["quantity"])


@needs_images
def test_no_overlap_when_limit_is_one(tmp_path):
    s, _ = run("workflows/orders-slow.yaml", tmp_path, max_concurrency=1)
    assert not s.timeline["revenue"].overlaps(s.timeline["quantity"])


@needs_images
def test_extended_workflow_runs_with_unchanged_engine(tmp_path):
    s, ws = run("workflows/orders-extended.yaml", tmp_path)
    assert all(st == JobState.SUCCESS for st in s.state.values())
    assert (ws / "report-archive.txt").exists()