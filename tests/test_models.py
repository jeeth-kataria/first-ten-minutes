"""Tests for models.py — Target validation and proof-rule logic."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
import yaml

from ftm.models import Fix, Target, Verdict, _compute_verdict

# --- helpers ---


def write_yaml(tmp_path: Path, data: dict, name: str = "target.yaml") -> Path:
    p = tmp_path / name
    p.write_text(yaml.dump(data, sort_keys=False))
    return p


VALID_DATA = {
    "name": "example-tool",
    "company": "Example Inc",
    "backer": "YC",
    "repo": "https://github.com/example/example-tool",
    "docs_start": "https://docs.example.com/quickstart",
    "docs_allowed": ["https://docs.example.com/"],
    "goal": "Install Example Tool and process a text file.",
    "image": "python:3.12-slim",
    "check": 'python -c "print(1)"',
}


# --- valid target ---


def test_valid_target(tmp_path: Path) -> None:
    path = write_yaml(tmp_path, VALID_DATA)
    t = Target.from_yaml(path)
    assert t.name == "example-tool"
    assert t.publish is False
    assert t.notified_on is None


# --- invalid: missing check ---


def test_missing_check(tmp_path: Path) -> None:
    data = {**VALID_DATA}
    del data["check"]
    path = write_yaml(tmp_path, data)
    with pytest.raises(Exception, match="check"):
        Target.from_yaml(path)


# --- invalid: publish true with no notified_on ---


def test_publish_without_notified_on(tmp_path: Path) -> None:
    data = {**VALID_DATA, "publish": True}
    path = write_yaml(tmp_path, data)
    with pytest.raises(Exception, match="notified_on"):
        Target.from_yaml(path)


# --- invalid: empty docs_allowed ---


def test_empty_docs_allowed(tmp_path: Path) -> None:
    data = {**VALID_DATA, "docs_allowed": []}
    path = write_yaml(tmp_path, data)
    with pytest.raises(Exception):
        Target.from_yaml(path)


# --- invalid: not a YAML mapping ---


def test_not_a_mapping(tmp_path: Path) -> None:
    p = tmp_path / "bad.yaml"
    p.write_text("- just a list\n- not a mapping\n")
    with pytest.raises(ValueError, match="not a valid YAML mapping"):
        Target.from_yaml(p)


# --- invalid: missing required field (name) ---


def test_missing_name(tmp_path: Path) -> None:
    data = {**VALID_DATA}
    del data["name"]
    path = write_yaml(tmp_path, data)
    with pytest.raises(Exception, match="name"):
        Target.from_yaml(path)


# --- publish true WITH notified_on is valid ---


def test_publish_with_notified_on(tmp_path: Path) -> None:
    data = {**VALID_DATA, "publish": True, "notified_on": dt.date(2026, 12, 20)}
    path = write_yaml(tmp_path, data)
    t = Target.from_yaml(path)
    assert t.publish is True


# --- verdict computation ---


def test_verdict_proven() -> None:
    assert _compute_verdict(0, 3) == Verdict.proven


def test_verdict_partial() -> None:
    assert _compute_verdict(0, 2) == Verdict.partial
    assert _compute_verdict(1, 3) == Verdict.partial


def test_verdict_failed() -> None:
    assert _compute_verdict(0, 0) == Verdict.failed
    assert _compute_verdict(1, 1) == Verdict.failed
    assert _compute_verdict(2, 1) == Verdict.failed


def test_fix_verdict_mismatch() -> None:
    with pytest.raises(ValueError, match="does not match counts"):
        Fix(
            target="x",
            cause="docs",
            original_pass_count=0,
            fixed_pass_count=2,
            verdict="proven",
        )
