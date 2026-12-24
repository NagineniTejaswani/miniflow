from typing import Literal, Optional

from pydantic import BaseModel, Field

MAX_YAML_CHARS = 256_000          # ~250 KB: stops giant pastes (see limitation L9)

RunStatus = Literal["RUNNING", "SUCCESS", "FAILED", "CANCELLED"]


# ---------- validate ----------
class ValidateRequest(BaseModel):
    yaml: str = Field(max_length=MAX_YAML_CHARS)


class JobNode(BaseModel):
    id: str
    image: str
    needs: list[str]
    max_attempts: int


class ValidateResult(BaseModel):
    valid: bool
    name: Optional[str] = None
    jobs: list[JobNode] = []
    errors: list[str] = []


# ---------- runs ----------
class RunSummary(BaseModel):
    run_id: str
    workflow_name: str
    status: RunStatus
    created_at: str
    finished_at: Optional[str]
    duration_seconds: Optional[float]
    looks_crashed: bool
    cancel_requested: bool
    can_cancel: bool
    can_recover: bool


class JobView(BaseModel):
    job_id: str
    state: str
    needs: list[str]
    image: Optional[str]
    attempts: int
    started_at: Optional[str]
    finished_at: Optional[str]
    duration_seconds: Optional[float]
    message: Optional[str]
    failure_kind: Optional[str]


class RunDetail(RunSummary):
    max_concurrency: int
    job_counts: dict[str, int]
    jobs: list[JobView]


class RunList(BaseModel):
    items: list[RunSummary]
    total: int
    limit: int
    offset: int


class AttemptView(BaseModel):
    attempt_no: int
    status: str
    exit_code: Optional[int]
    failure_kind: Optional[str]
    message: Optional[str]
    stdout: str
    stderr: str
    started_at: str
    finished_at: Optional[str]
    duration_seconds: Optional[float]


# ---------- dashboard ----------
class AttentionItem(BaseModel):
    run: RunSummary
    reason: str


class Dashboard(BaseModel):
    totals: dict[str, int]
    running: int
    failed_last_24h: int
    recent: list[RunSummary]
    needs_attention: list[AttentionItem]