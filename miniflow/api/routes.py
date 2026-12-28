from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request

from ..parser import WorkflowError, parse_workflow
from ..storage import run_looks_crashed
from . import views
from .deps import open_store
from .schemas import (AttemptView, Dashboard, JobNode, RunDetail, RunList,
                      RunStatus, ValidateRequest, ValidateResult,RunInputs)
import sqlite3
import time
from pathlib import Path

from fastapi import Response

from .schemas import (ActionResult, StartedRun, StartRunRequest, WorkflowDetail,
                      WorkflowSave, WorkflowSummary, Limits)
from .starter import begin_run, parse_or_422, to_provided
from ..inputs import describe_previous

router = APIRouter(prefix="/api")

def _now() -> datetime:
    return datetime.now(timezone.utc)


@router.get("/health")
def health():
    return {"status": "ok"}


@router.post("/workflows/validate", response_model=ValidateResult)
def validate_workflow(body: ValidateRequest):
    """Runs the SAME validation as `miniflow validate`. Saves nothing."""
    try:
        wf = parse_workflow(body.yaml)
    except WorkflowError as e:
        return ValidateResult(valid=False, errors=[str(e)])
    jobs = [JobNode(id=n, image=j.image, needs=j.needs, max_attempts=j.retry.max_attempts)
            for n, j in wf.jobs.items()]
    return ValidateResult(valid=True, name=wf.name, jobs=jobs, inputs=views.input_infos(wf))

@router.get("/runs", response_model=RunList)
def list_runs(
    request: Request,
    status: Optional[RunStatus] = None,
    workflow: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    now = _now()
    with open_store(request) as store:
        rows = store.list_runs(limit, offset, status, workflow)
        total = store.count_runs(status, workflow)
        items = [views.run_summary(r, now) for r in rows]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/runs/{run_id}", response_model=RunDetail)
def get_run(run_id: str, request: Request):
    now = _now()
    with open_store(request) as store:
        run = store.get_run(run_id)
        if run is None:
            raise HTTPException(404, f"Unknown run: {run_id}")
        return views.run_detail(store, run, now)


@router.get("/runs/{run_id}/jobs/{job_id}/attempts", response_model=list[AttemptView])
def get_attempts(run_id: str, job_id: str, request: Request):
    with open_store(request) as store:
        if store.get_run(run_id) is None:
            raise HTTPException(404, f"Unknown run: {run_id}")
        if job_id not in {j["job_id"] for j in store.get_jobs(run_id)}:
            raise HTTPException(404, f"Unknown job '{job_id}' in run {run_id}")
        # A job that never ran (SKIPPED, PENDING) is valid and has no attempts: return []
        return [views.attempt_view(a) for a in store.get_attempts(run_id, job_id)]


@router.get("/dashboard", response_model=Dashboard)
def dashboard(request: Request):
    now = _now()
    since = (now - timedelta(hours=24)).isoformat(timespec="milliseconds")
    with open_store(request) as store:
        totals = store.count_by_status()
        failed_24h = store.count_by_status(since).get("FAILED", 0)
        recent = [views.run_summary(r, now) for r in store.list_runs(5)]

        attention, seen = [], set()
        for r in store.list_runs(200, status="RUNNING"):
            if run_looks_crashed(r, now=now.timestamp()):
                attention.append({"run": views.run_summary(r, now),
                                  "reason": "Engine not responding. Use Recover."})
                seen.add(r["run_id"])
        for rid in store.runs_with_unknown_outcome():
            run = store.get_run(rid)
            if run and rid not in seen:
                attention.append({"run": views.run_summary(run, now),
                                  "reason": "A job's outcome is unknown. "
                                            "Check its side effects manually."})
    return {"totals": totals, "running": totals.get("RUNNING", 0),
            "failed_last_24h": failed_24h, "recent": recent,
            "needs_attention": attention[:10]}

# ---------- saved workflows ----------

@router.get("/workflows", response_model=list[WorkflowSummary])
def list_workflows(request: Request):
    with open_store(request) as store:
        counts = store.workflow_run_counts()
        return [views.workflow_summary(store, r, counts) for r in store.list_workflows()]


@router.post("/workflows", response_model=WorkflowDetail, status_code=201)
def create_workflow(body: WorkflowSave, request: Request):
    wf = parse_or_422(body.yaml)
    with open_store(request) as store:
        if store.get_workflow_by_name(wf.name):
            raise HTTPException(409, f"A workflow named '{wf.name}' already exists")
        try:
            wid = store.create_workflow(wf.name, body.yaml)
        except sqlite3.IntegrityError:
            raise HTTPException(409, f"A workflow named '{wf.name}' already exists")
        return views.workflow_detail(store, store.get_workflow(wid))


def _workflow_or_404(store, workflow_id: str):
    row = store.get_workflow(workflow_id)
    if row is None:
        raise HTTPException(404, f"Unknown workflow: {workflow_id}")
    return row


@router.get("/workflows/{workflow_id}", response_model=WorkflowDetail)
def get_workflow(workflow_id: str, request: Request):
    with open_store(request) as store:
        return views.workflow_detail(store, _workflow_or_404(store, workflow_id))


@router.put("/workflows/{workflow_id}", response_model=WorkflowDetail)
def update_workflow(workflow_id: str, body: WorkflowSave, request: Request):
    wf = parse_or_422(body.yaml)
    with open_store(request) as store:
        row = _workflow_or_404(store, workflow_id)
        if store.has_running_run(row["name"]):
            raise HTTPException(409, "This workflow has a running run. "
                                     "Wait for it to finish or cancel it first.")
        other = store.get_workflow_by_name(wf.name)
        if other and other["workflow_id"] != workflow_id:
            raise HTTPException(409, f"A workflow named '{wf.name}' already exists")
        try:
            store.update_workflow(workflow_id, wf.name, body.yaml)
        except sqlite3.IntegrityError:
            raise HTTPException(409, f"A workflow named '{wf.name}' already exists")
        return views.workflow_detail(store, store.get_workflow(workflow_id))


@router.delete("/workflows/{workflow_id}", status_code=204)
def delete_workflow(workflow_id: str, request: Request):
    with open_store(request) as store:
        row = _workflow_or_404(store, workflow_id)
        if store.has_running_run(row["name"]):
            raise HTTPException(409, "This workflow has a running run. "
                                     "Wait for it to finish or cancel it first.")
        store.delete_workflow(workflow_id)       # run history is kept
    return Response(status_code=204)

# ---------- cancel and recover ----------

@router.post("/runs/{run_id}/cancel", response_model=ActionResult)
def cancel_run(run_id: str, request: Request):
    now = _now()
    with open_store(request) as store:
        run = store.get_run(run_id)
        if run is None:
            raise HTTPException(404, f"Unknown run: {run_id}")
        if run["status"] != "RUNNING":
            raise HTTPException(409, f"Run is already {run['status']}; too late to cancel.")
        if run_looks_crashed(run, now=now.timestamp()):
            raise HTTPException(409, "The engine is not responding. Use Recover first.")
        if run["cancel_requested"]:
            return {"ok": True, "run_id": run_id,
                    "message": "Cancellation was already requested."}
        if not store.request_cancel(run_id):         # the database has the final word
            raise HTTPException(409, "The run finished just now; too late to cancel.")
    return {"ok": True, "run_id": run_id,
            "message": "Cancel requested. The engine will stop the jobs shortly."}


RECOVER_COOLDOWN = 20.0          # seconds


@router.post("/runs/{run_id}/recover", response_model=ActionResult, status_code=202)
def recover_run(run_id: str, request: Request):
    now = _now()
    with open_store(request) as store:
        run = store.get_run(run_id)
        if run is None:
            raise HTTPException(404, f"Unknown run: {run_id}")
        if not run_looks_crashed(run, now=now.timestamp()):
            raise HTTPException(409, "Nothing to recover: the run is finished, "
                                     "or its engine is still alive.")
    state = request.app.state
    with state.start_lock:
        last = state.recovering.get(run_id)
        if last is not None and time.monotonic() - last < RECOVER_COOLDOWN:
            raise HTTPException(409, "Recovery was just started for this run.")
        state.recovering[run_id] = time.monotonic()
        try:
            state.launcher.recover(run_id)
        except Exception as e:
            state.recovering.pop(run_id, None)
            raise HTTPException(500, f"Could not start recovery: {e}")
    return {"ok": True, "run_id": run_id,
            "message": "Recovery started. Finished jobs will be adopted, not rerun."}

@router.get("/limits", response_model=Limits)
def limits(request: Request):
    with open_store(request) as store:
        return {"max_active_runs": request.app.state.max_active_runs,
                "active_runs": store.count_active_runs()}


@router.get("/workflow-names", response_model=list[str])
def workflow_names(request: Request):
    with open_store(request) as store:
        return store.distinct_workflow_names()

@router.post("/workflows/{workflow_id}/runs", response_model=StartedRun, status_code=202)
def start_run(workflow_id: str, request: Request, body: Optional[StartRunRequest] = None):
    body = body or StartRunRequest()
    with open_store(request) as store:
        row = _workflow_or_404(store, workflow_id)
        values, extras = to_provided(body)
        run_id = begin_run(request, store, row["yaml"], body.max_concurrency,
                           values, extras, body.reuse_from)
    return {"run_id": run_id, "status": "RUNNING"}


@router.post("/runs/{run_id}/rerun", response_model=StartedRun, status_code=202)
def rerun(run_id: str, request: Request, body: Optional[StartRunRequest] = None):
    """A NEW run from the old run's YAML snapshot. Previous input files are reused
    unless the body replaces them, and everything passes through the same gate."""
    with open_store(request) as store:
        run = store.get_run(run_id)
        if run is None:
            raise HTTPException(404, f"Unknown run: {run_id}")
        if run["status"] == "RUNNING":
            raise HTTPException(409, "This run is still active. Cancel it or wait for it.")
        values, extras = to_provided(body) if body else ({}, [])
        sent = body is not None and "max_concurrency" in body.model_fields_set
        concurrency = body.max_concurrency if sent else run["max_concurrency"]
        new_id = begin_run(request, store, run["workflow_yaml"], concurrency,
                           values, extras, reuse_from=run_id)
    return {"run_id": new_id, "status": "RUNNING"}


@router.get("/runs/{run_id}/inputs", response_model=RunInputs)
def run_inputs(run_id: str, request: Request):
    """Everything the Re-run dialog needs: declared inputs (from the run's own
    snapshot) and what the run was given before (names and sizes only)."""
    with open_store(request) as store:
        run = store.get_run(run_id)
        if run is None:
            raise HTTPException(404, f"Unknown run: {run_id}")
        try:
            declared = views.input_infos(parse_workflow(run["workflow_yaml"]))
        except WorkflowError:
            declared = []
        name, concurrency = run["workflow_name"], run["max_concurrency"]
    previous = describe_previous(Path(request.app.state.runs_dir).resolve() / run_id)
    return {**previous, "declared": declared, "workflow_name": name,
            "max_concurrency": concurrency}