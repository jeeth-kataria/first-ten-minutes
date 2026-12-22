"""Pydantic models: Target, Step, Run, Diagnosis, Fix, Label."""

from __future__ import annotations

import datetime as dt
from enum import StrEnum
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_validator

# --- Target (loaded from YAML) ---


class Target(BaseModel):
    name: str
    company: str
    backer: str = ""
    repo: str
    docs_start: str
    docs_allowed: list[str] = Field(min_length=1)
    goal: str
    image: str = "python:3.12-slim"
    alt_images: list[str] = Field(default_factory=list)
    product_env: list[str] = Field(default_factory=list)
    check: str
    publish: bool = False
    notified_on: dt.date | None = None
    notes: str = ""

    @model_validator(mode="after")
    def publish_requires_notified(self) -> Target:
        if self.publish and self.notified_on is None:
            raise ValueError("publish is true but notified_on is not set")
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> Target:
        path = Path(path)
        with open(path) as f:
            data = yaml.safe_load(f)
        if not isinstance(data, dict):
            raise ValueError(f"{path} is not a valid YAML mapping")
        return cls(**data)


# --- Step (one action in a trace) ---


class Step(BaseModel):
    index: int
    tool: str
    input: dict = Field(default_factory=dict)
    output: str = ""
    exit_code: int | None = None
    elapsed_s: float = 0.0
    tainted: bool = False


# --- Run ---


class RunStatus(StrEnum):
    running = "running"
    passed = "passed"
    failed = "failed"
    error = "error"
    timeout = "timeout"


class Run(BaseModel):
    run_id: str
    target: str
    model: str = ""
    image_digest: str = ""
    docs_snapshot_hash: str = ""
    status: RunStatus = RunStatus.running
    steps: list[Step] = Field(default_factory=list)
    check_exit_code: int | None = None
    check_output: str = ""
    total_cost_usd: float = 0.0
    started_at: dt.datetime | None = None
    finished_at: dt.datetime | None = None
    tainted: bool = False


# --- Cause ---


class Cause(StrEnum):
    docs = "docs"
    product = "product"
    environment = "environment"
    agent = "agent"
    unclear = "unclear"


# --- Experiment (one diagnostic experiment) ---


class Experiment(BaseModel):
    kind: Literal["literal_replay", "environment_swap", "version_swap", "minimal_edit"]
    description: str
    command: str = ""
    image: str = ""
    result: str = ""
    passed: bool = False
    rules_out: list[Cause] = Field(default_factory=list)


# --- Diagnosis ---


class Diagnosis(BaseModel):
    target: str
    cause: Cause
    secondary_cause: Cause | None = None
    summary: str = ""
    experiments: list[Experiment] = Field(min_length=1)


# --- Fix ---


class Verdict(StrEnum):
    proven = "proven"
    partial = "partial"
    failed = "failed"


class Fix(BaseModel):
    target: str
    cause: Cause
    description: str = ""
    patch: str = ""
    original_pass_count: int = Field(ge=0, le=3)
    fixed_pass_count: int = Field(ge=0, le=3)
    verdict: Verdict

    @model_validator(mode="after")
    def verdict_matches_counts(self) -> Fix:
        expected = _compute_verdict(self.original_pass_count, self.fixed_pass_count)
        if self.verdict != expected:
            raise ValueError(
                f"verdict {self.verdict.value} does not match counts "
                f"{self.original_pass_count}/{self.fixed_pass_count} (expected {expected.value})"
            )
        return self


def _compute_verdict(original: int, fixed: int) -> Verdict:
    if original == 0 and fixed == 3:
        return Verdict.proven
    if fixed > original:
        return Verdict.partial
    return Verdict.failed


# --- Label (human annotation) ---


class Label(BaseModel):
    target: str
    run_id: str
    human_cause: Cause
    reason: str = ""
    labeled_at: dt.datetime | None = None
