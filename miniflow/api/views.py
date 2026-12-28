from datetime import datetime

from ..parser import WorkflowError, parse_workflow
from ..storage import run_looks_crashed

TERMINAL = {"SUCCESS", "FAILED", "SKIPPED", "CANCELLED"}
IN_PROGRESS = {"RUNNING", "RETRYING"}


def seconds(start: str | None, end: str | None) -> float | None:
    if not start or not end:
        return None
    delta = datetime.fromisoformat(end) - datetime.fromisoformat(start)
    return round(delta.total_seconds(), 2)


def run_summary(run, now: datetime) -> dict:
    running = run["status"] == "RUNNING"
    crashed = run_looks_crashed(run, now=now.timestamp())
    cancel_requested = bool(run["cancel_requested"])
    end = run["finished_at"] or (now.isoformat() if running else None)
    return {
        "run_id": run["run_id"],
        "workflow_name": run["workflow_name"],
        "status": run["status"],
        "created_at": run["created_at"],
        "finished_at": run["finished_at"],
        "duration_seconds": seconds(run["created_at"], end),
        "looks_crashed": crashed,
        "cancel_requested": cancel_requested,
        "can_cancel": running and not crashed and not cancel_requested,
        "can_recover": crashed,
    }


def run_detail(store, run, now: datetime) -> dict:
    # The graph (needs, image) comes from the run's own YAML snapshot, never from a file on disk.
    needs: dict[str, list[str]] = {}
    images: dict[str, str] = {}
    inputs: list[dict] = []
    try:
        workflow = parse_workflow(run["workflow_yaml"])
        needs = {n: j.needs for n, j in workflow.jobs.items()}
        images = {n: j.image for n, j in workflow.jobs.items()}
        inputs = input_infos(workflow)
    except WorkflowError:
        pass                                 # old or odd snapshot: show states without the graph

    jobs, counts = [], {}
    for row in store.get_job_overview(run["run_id"]):
        state = row["state"]
        counts[state] = counts.get(state, 0) + 1
        finished = row["finished_at"] if state in TERMINAL else None
        end = finished or (now.isoformat() if state in IN_PROGRESS else None)
        jobs.append({
            "job_id": row["job_id"],
            "state": state,
            "needs": needs.get(row["job_id"], []),
            "image": images.get(row["job_id"]),
            "attempts": row["attempts"],
            "started_at": row["started_at"],
            "finished_at": finished,
            "duration_seconds": seconds(row["started_at"], end),
            "message": row["message"],
            "failure_kind": row["failure_kind"],
        })
    return {**run_summary(run, now),
            "max_concurrency": run["max_concurrency"],
            "job_counts": counts,
            "jobs": jobs,
            "inputs": inputs}


def attempt_view(a) -> dict:
    return {
        "attempt_no": a["attempt_no"], "status": a["status"],
        "exit_code": a["exit_code"], "failure_kind": a["failure_kind"],
        "message": a["message"],
        "stdout": a["stdout"] or "", "stderr": a["stderr"] or "",
        "started_at": a["started_at"], "finished_at": a["finished_at"],
        "duration_seconds": seconds(a["started_at"], a["finished_at"]),
    }

def workflow_summary(store, row, counts=None) -> dict:
    """`counts` can be passed in so a list does not recompute it for every row."""
    counts = store.workflow_run_counts() if counts is None else counts
    c = counts.get(row["name"], {"total": 0, "active": 0, "crashed": 0})
    try:
        parsed = parse_workflow(row["yaml"])
        job_count, inputs = len(parsed.jobs), input_infos(parsed)
    except WorkflowError:
        job_count, inputs = None, []
    last = store.latest_run_for(row["name"])
    return {
        "workflow_id": row["workflow_id"], "name": row["name"], "job_count": job_count,
        "created_at": row["created_at"], "updated_at": row["updated_at"],
        "last_run_id": last["run_id"] if last else None,
        "last_run_status": last["status"] if last else None,
        "has_running_run": store.has_running_run(row["name"]),
        "active_runs": c["active"], "crashed_runs": c["crashed"], "total_runs": c["total"],
        "inputs": inputs,
    }


def workflow_detail(store, row, counts=None) -> dict:
    return {**workflow_summary(store, row, counts), "yaml": row["yaml"]}

def input_infos(wf) -> list[dict]:
    out = []
    for pid, s in wf.inputs.items():
        target = s.filename if s.type == "file" else (f"{pid}.txt" if s.type == "text" else None)
        out.append({"id": pid, "type": s.type, "filename": target, "required": s.required,
                    "description": s.description, "accept": s.accept,
                    "max_files": s.max_files, "default": s.default})
    return out