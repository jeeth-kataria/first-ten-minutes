"""Tests for label.py — stats computation."""

from __future__ import annotations

from ftm.label import compute_stats, format_stats, save_label
from ftm.models import Cause, Label, Run


def make_run(target: str, status: str, cost: float = 0.1) -> Run:
    return Run(
        run_id=f"{target}-001",
        target=target,
        status=status,
        total_cost_usd=cost,
    )


def test_compute_stats_basic() -> None:
    runs = [
        make_run("a", "passed"),
        make_run("a", "failed"),
        make_run("b", "passed"),
    ]
    labels = [
        Label(target="a", run_id="a-001", human_cause=Cause.docs),
    ]
    stats = compute_stats(runs, labels)
    assert stats["total_runs"] == 3
    assert stats["passed"] == 2
    assert stats["failed"] == 1
    assert stats["targets"]["a"]["passed"] == 1
    assert stats["cause_counts"]["docs"] == 1


def test_compute_stats_agreement() -> None:
    runs = [make_run("a", "failed")]
    labels = [
        Label(target="a", run_id="a-001", human_cause=Cause.docs),
        Label(target="b", run_id="b-001", human_cause=Cause.product),
    ]
    diagnoses = {"a": Cause.docs, "b": Cause.environment}

    stats = compute_stats(runs, labels, diagnoses)
    assert stats["agreement"]["matches"] == 1
    assert stats["agreement"]["comparisons"] == 2
    assert stats["agreement"]["percent"] == 50.0


def test_format_stats() -> None:
    stats = {
        "total_runs": 5,
        "passed": 3,
        "failed": 2,
        "tainted": 0,
        "total_cost_usd": 0.5,
        "targets": {"a": {"passed": 2, "failed": 1, "total": 3}},
        "cause_counts": {"docs": 1},
        "agreement": {"matches": 1, "comparisons": 1, "percent": 100.0},
    }
    output = format_stats(stats)
    assert "5" in output
    assert "docs" in output
    assert "100.0%" in output


def test_save_and_load_label(tmp_path) -> None:
    label = Label(
        target="test",
        run_id="test-001",
        human_cause=Cause.docs,
        reason="Docs missed a step",
    )
    path = save_label(label, tmp_path)
    assert path.exists()
    assert "test" in path.name
