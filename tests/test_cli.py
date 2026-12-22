"""Integration tests for the CLI using typer's CliRunner."""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

import yaml
from typer.testing import CliRunner

from ftm.cli import app

runner = CliRunner()
TEMPLATE = Path(__file__).parent.parent / "targets" / "_template.yaml"


# --- validate ---


def test_validate_template() -> None:
    result = runner.invoke(app, ["validate", str(TEMPLATE)])
    assert result.exit_code == 0
    assert "OK" in result.output


def test_validate_bad_file(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("not_a_name: true\n")
    result = runner.invoke(app, ["validate", str(bad)])
    assert result.exit_code == 1
    assert "INVALID" in result.output


def test_validate_nonexistent() -> None:
    result = runner.invoke(app, ["validate", "/nonexistent/target.yaml"])
    assert result.exit_code != 0


# --- stats ---


def test_stats_no_runs(tmp_path: Path) -> None:
    """stats with no runs/ directory gives an error."""
    old_cwd = os.getcwd()
    os.chdir(tmp_path)
    try:
        result = runner.invoke(app, ["stats"])
        assert result.exit_code == 1
        assert "No runs found" in result.output
    finally:
        os.chdir(old_cwd)


# --- site ---


def test_site_builds(tmp_path: Path) -> None:
    """site command builds output to site/ directory."""
    # Create a targets/ dir with a published target
    targets_dir = tmp_path / "targets"
    targets_dir.mkdir()
    data = {
        "name": "cli-test",
        "company": "Test",
        "repo": "https://github.com/test/test",
        "docs_start": "https://docs.test.com/",
        "docs_allowed": ["https://docs.test.com/"],
        "goal": "Test goal",
        "check": "exit 0",
        "publish": True,
        "notified_on": str(dt.date(2026, 12, 20)),
    }
    (targets_dir / "test.yaml").write_text(yaml.dump(data))

    old_cwd = os.getcwd()
    os.chdir(tmp_path)
    try:
        result = runner.invoke(app, ["site"])
        assert result.exit_code == 0
        assert "Site built" in result.output
        assert (tmp_path / "site" / "index.html").exists()
        assert (tmp_path / "site" / "methods.html").exists()
    finally:
        os.chdir(old_cwd)


# --- help ---


def test_help_lists_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for cmd in [
        "validate", "snapshot", "attempt", "diagnose",
        "fix", "label", "stats", "site",
    ]:
        assert cmd in result.output


# --- label ---


def test_label_saves(tmp_path: Path) -> None:
    """label command with valid options saves a label file."""
    old_cwd = os.getcwd()
    os.chdir(tmp_path)
    try:
        result = runner.invoke(app, [
            "label", str(TEMPLATE),
            "--run-id", "test-001",
            "--cause", "docs",
            "--reason", "Missing step",
        ])
        assert result.exit_code == 0
        assert "Label saved" in result.output
        # Check the file was created
        label_files = list((tmp_path / "labels").glob("*.json"))
        assert len(label_files) == 1
    finally:
        os.chdir(old_cwd)


def test_label_invalid_cause() -> None:
    result = runner.invoke(app, [
        "label", str(TEMPLATE),
        "--run-id", "test-001",
        "--cause", "nonsense",
    ])
    assert result.exit_code == 1
    assert "Invalid cause" in result.output
