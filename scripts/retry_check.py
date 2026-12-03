import argparse
from pathlib import Path

from miniflow.docker_executor import DockerJobExecutor
from miniflow.faults import FaultInjectingExecutor, with_retry
from miniflow.parser import load_workflow
from miniflow.scheduler import Scheduler
from miniflow.storage import StateStore
from miniflow.workspace import create_run_workspace

p = argparse.ArgumentParser(description="Retry-test ANY workflow")
p.add_argument("workflow")
p.add_argument("--input", default=None)
p.add_argument("--fail", nargs="*", default=[],
               help="job=N : make that job fail its first N attempts "
                    "(default: every job fails twice)")
p.add_argument("--attempts", type=int, default=3)
a = p.parse_args()

wf = with_retry(load_workflow(a.workflow),
                max_attempts=a.attempts, delay=0.5, backoff=2)
failures = ({k: int(v) for k, v in (x.split("=") for x in a.fail)}
            if a.fail else {name: 2 for name in wf.jobs})

run_id, ws = create_run_workspace("runs", a.input)
store = StateStore(Path("runs") / "miniflow.db")
store.create_run(run_id, wf.name, Path(a.workflow).read_text(encoding="utf-8"),
                 str(ws), list(wf.jobs), 4)

s = Scheduler.from_workflow(wf, recorder=store.recorder(run_id))
s.run(FaultInjectingExecutor(DockerJobExecutor(workspace=str(ws)), failures))

print(f"Run {run_id}")
for name in wf.jobs:
    print(f"{name:<14} {s.state[name].value:<8} attempts={s.attempts.get(name, 0)}")