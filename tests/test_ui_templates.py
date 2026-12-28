from pathlib import Path

import pytest

from miniflow.docker_executor import APPROVED_IMAGES, APPROVED_PREFIXES
from miniflow.parser import parse_workflow

FOLDER = Path(__file__).resolve().parent.parent / "frontend" / "src" / "templates"
TEMPLATES = sorted(FOLDER.glob("*.yaml"))


def test_all_four_templates_exist():
    assert [p.name for p in TEMPLATES] == ["hello.yaml", "inputs-demo.yaml", "orders-pipeline.yaml", "parallel-pipeline.yaml", "retry-demo.yaml"]


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.name)
def test_template_is_valid_and_uses_approved_images(path):
    wf = parse_workflow(path.read_text(encoding="utf-8"))
    for name, job in wf.jobs.items():
        assert job.image in APPROVED_IMAGES or job.image.startswith(APPROVED_PREFIXES), (name, job.image)


def test_template_names_are_unique():
    names = [parse_workflow(p.read_text(encoding="utf-8")).name for p in TEMPLATES]
    assert len(names) == len(set(names))


def test_retry_template_really_retries():
    wf = parse_workflow((FOLDER / "retry-demo.yaml").read_text(encoding="utf-8"))
    assert wf.jobs["flaky"].retry.max_attempts == 4

def test_input_declarations_in_templates():
    load = lambda n: parse_workflow((FOLDER / n).read_text(encoding="utf-8"))   # noqa: E731
    assert load("orders-pipeline.yaml").inputs["orders"].filename == "orders.csv"
    assert {"notes", "extra_data", "greeting"} == set(load("inputs-demo.yaml").inputs)
    for plain in ("hello.yaml", "parallel-pipeline.yaml", "retry-demo.yaml"):
        assert load(plain).inputs == {}                      # backward compatibility