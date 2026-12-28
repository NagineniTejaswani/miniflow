import re
from typing import Literal, Optional

from pydantic import field_validator, model_validator, BaseModel, ConfigDict, Field
from enum import Enum
from .retry import RetryPolicy

SAFE_FILENAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
INPUT_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,49}$")
ACCEPT_ITEM = re.compile(r"^\.[A-Za-z0-9]{1,10}$")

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

class InputSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["file", "files", "text"]
    filename: Optional[str] = None
    required: bool = True
    description: str = Field(default="", max_length=300)
    accept: list[str] = Field(default_factory=list, max_length=10)
    max_files: int = Field(default=10, ge=1, le=10)
    default: Optional[str] = Field(default=None, max_length=10_000)

    @field_validator("accept")
    @classmethod
    def _accept_format(cls, v: list[str]) -> list[str]:
        for item in v:
            if not ACCEPT_ITEM.match(item):
                raise ValueError(f"accept entries look like '.csv', got {item!r}")
        return v

    @model_validator(mode="after")
    def _consistent(self):
        if self.type == "file":
            if not self.filename:
                raise ValueError("a 'file' input needs a filename")
            if not SAFE_FILENAME.match(self.filename):
                raise ValueError("filename may contain letters, digits, '.', '_' and '-' only")
            if self.accept and not any(self.filename.lower().endswith(a.lower()) for a in self.accept):
                raise ValueError(f"filename '{self.filename}' does not match accept {self.accept}")
        elif self.filename is not None:
            raise ValueError("'filename' is only allowed for type 'file'")
        if self.default is not None and self.type != "text":
            raise ValueError("'default' is only allowed for type 'text'")
        if self.accept and self.type == "text":
            raise ValueError("'accept' is not allowed for type 'text'")
        if "max_files" in self.model_fields_set and self.type != "files":
            raise ValueError("'max_files' is only allowed for type 'files'")
        return self

class Workflow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    inputs: dict[str, InputSpec] = Field(default_factory=dict)
    jobs: dict[str, Job] = Field(min_length=1)

    @model_validator(mode="after")
    def _inputs_are_consistent(self):
        written: dict[str, str] = {}
        for pid, spec in self.inputs.items():
            if not INPUT_ID.match(pid):
                raise ValueError(
                    f"input id '{pid}' must start with a letter and use letters, digits and '_'")
            target = (spec.filename if spec.type == "file"
                      else f"{pid}.txt" if spec.type == "text" else None)
            if target:
                if target.lower() in written:
                    raise ValueError(
                        f"inputs '{written[target.lower()]}' and '{pid}' both write '{target}'")
                written[target.lower()] = pid
        return self