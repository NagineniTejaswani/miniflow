import random

from pydantic import BaseModel, ConfigDict, Field, field_validator

FAILURE_KINDS = {"EXIT_CODE", "TIMEOUT", "OOM", "STARTUP_ERROR", "INTERNAL_ERROR"}


class RetryPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_attempts: int = Field(default=1, ge=1, le=10)   # 1 = no retry
    delay: float = Field(default=1.0, ge=0, le=300)
    backoff: float = Field(default=2.0, ge=1, le=10)
    max_delay: float = Field(default=60.0, ge=0, le=3600)
    jitter: bool = False
    retry_on: list[str] = Field(default_factory=lambda: ["EXIT_CODE", "TIMEOUT"])

    @field_validator("retry_on")
    @classmethod
    def _known_kinds(cls, v: list[str]) -> list[str]:
        bad = set(v) - FAILURE_KINDS
        if bad:
            raise ValueError(f"unknown failure kinds: {sorted(bad)}")
        return v


def should_retry(policy: RetryPolicy, kind: str, attempt_no: int) -> bool:
    """attempt_no = the attempt that just failed (1-based)."""
    return attempt_no < policy.max_attempts and kind in policy.retry_on


def next_delay(policy: RetryPolicy, attempt_no: int, rng=random.random) -> float:
    """Seconds to wait after attempt `attempt_no` failed."""
    wait = min(policy.delay * policy.backoff ** (attempt_no - 1), policy.max_delay)
    return wait * rng() if policy.jitter else wait