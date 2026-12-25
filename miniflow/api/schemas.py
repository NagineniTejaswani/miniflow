from typing import Literal, Optional

from pydantic import BaseModel, Field
import re

from pydantic import field_validator, model_validator

SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
MAX_INPUT_CHARS = 5_000_000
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

class WorkflowSave(BaseModel):
    yaml: str = Field(max_length=MAX_YAML_CHARS)


class WorkflowSummary(BaseModel):
    workflow_id: str
    name: str
    job_count: Optional[int]
    created_at: str
    updated_at: str
    last_run_id: Optional[str]
    last_run_status: Optional[str]
    has_running_run: bool
    active_runs: int
    crashed_runs: int
    total_runs: int


class WorkflowDetail(WorkflowSummary):
    yaml: str


class InputFile(BaseModel):
    name: str
    content: str

    @field_validator("name")
    @classmethod
    def _safe_name(cls, v: str) -> str:
        if not SAFE_NAME.match(v):
            raise ValueError("file name may contain letters, digits, '.', '_' and '-' only")
        return v


class StartRunRequest(BaseModel):
    max_concurrency: int = Field(4, ge=1, le=8)
    inputs: list[InputFile] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def _check_inputs(self):
        names = [f.name for f in self.inputs]
        if len(names) != len(set(names)):
            raise ValueError("duplicate input file names")
        if sum(len(f.content) for f in self.inputs) > MAX_INPUT_CHARS:
            raise ValueError("input files are too large (5 MB limit)")
        return self


class StartedRun(BaseModel):
    run_id: str
    status: str


class ActionResult(BaseModel):
    ok: bool
    message: str
    run_id: Optional[str] = None

class Limits(BaseModel):
    max_active_runs: int
    active_runs: int