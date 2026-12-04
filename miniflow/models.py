from pydantic import BaseModel, ConfigDict, Field

from enum import Enum
from .retry import RetryPolicy

class JobState(str, Enum):
    PENDING = "PENDING"
    READY = "READY"
    RUNNING = "RUNNING"
    RETRYING = "RETRYING" 
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"
    

class Job(BaseModel):
    model_config = ConfigDict(extra="forbid")  # reject unknown fields

    image: str = Field(min_length=1)
    command: list[str] = Field(min_length=1)
    needs: list[str] = Field(default_factory=list)
    timeout: int = Field(default=60, gt=0, le=3600)
    retry: RetryPolicy = Field(default_factory=RetryPolicy) 
    grace_period: int = Field(default=5, ge=0, le=30)
    idempotent: bool = False      #safe to run again if the outcome is unknown

class Workflow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    jobs: dict[str, Job] = Field(min_length=1)