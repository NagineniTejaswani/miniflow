from pathlib import Path

import pytest

from miniflow.executor import FakeExecutor
from miniflow.faults import FaultInjectingExecutor, with_retry
from miniflow.models import JobState
from miniflow.parser import load_workflow
from miniflow.scheduler import Scheduler

WORKFLOWS = sorted(Path("workflows").glob("*.yaml"))
FAST = dict(max_attempts=3, delay=0.01, backoff=1)


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_job_recovers_after_two_failures(path):
    wf = with_retry(load_workflow(str(path)), **FAST)
    ex = FaultInjectingExecutor(FakeExecutor(), {n: 2 for n in wf.jobs})
    s = Scheduler.from_workflow(wf)
    s.run(ex)
    assert all(st == JobState.SUCCESS for st in s.state.values())
    assert all(s.attempts[n] == 3 for n in wf.jobs)


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_exhausted_retries_skip_everything_downstream(path):
    wf = with_retry(load_workflow(str(path)), **FAST)
    root = next(n for n, j in wf.jobs.items() if not j.needs)
    ex = FaultInjectingExecutor(FakeExecutor(), {root: 99})
    s = Scheduler.from_workflow(wf)
    s.run(ex)
    assert s.state[root] == JobState.FAILED
    assert s.attempts[root] == 3                       # bounded
    for name in wf.jobs:
        if name != root and root in s.graph[name]:
            assert s.state[name] == JobState.SKIPPED