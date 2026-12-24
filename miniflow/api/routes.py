from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request

from ..parser import WorkflowError, parse_workflow
from ..storage import run_looks_crashed
from . import views
from .deps import open_store
from .schemas import (AttemptView, Dashboard, JobNode, RunDetail, RunList,
                      RunStatus, ValidateRequest, ValidateResult)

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
    return ValidateResult(valid=True, name=wf.name, jobs=jobs)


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