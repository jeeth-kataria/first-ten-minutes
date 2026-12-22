"""Tests for fix.py — proof rule and verdict logic."""

from __future__ import annotations

from pathlib import Path

from ftm.fix import build_fix, compute_verdict, run_proof
from ftm.models import Cause, Verdict

FIXTURES = Path(__file__).parent / "fixtures" / "toys"


# --- compute_verdict ---


def test_verdict_proven() -> None:
    assert compute_verdict(0, 3) == Verdict.proven


def test_verdict_partial_0_to_2() -> None:
    assert compute_verdict(0, 2) == Verdict.partial


def test_verdict_partial_1_to_3() -> None:
    assert compute_verdict(1, 3) == Verdict.partial


def test_verdict_failed_no_improvement() -> None:
    assert compute_verdict(0, 0) == Verdict.failed
    assert compute_verdict(1, 1) == Verdict.failed


def test_verdict_failed_regression() -> None:
    assert compute_verdict(2, 1) == Verdict.failed


# --- run_proof ---


def test_run_proof_passes() -> None:
    """Commands that always succeed get 3/3."""
    cmds = ["echo hello > out.txt"]
    check = "test -s out.txt"
    passes = run_proof(cmds, check, "fake", runs=3)
    assert passes == 3


def test_run_proof_fails() -> None:
    """Commands that always fail get 0/3."""
    cmds = ["exit 1"]
    check = "test -s out.txt"
    passes = run_proof(cmds, check, "fake", runs=3)
    assert passes == 0


# --- build_fix for bad_docs toy ---


def test_fix_bad_docs_proven() -> None:
    """Fixing the docs (adding --output) turns 0/3 into 3/3."""
    original_cmds = ["python3 calc.py 2 3"]
    fixed_cmds = ["python3 calc.py 2 3 --output result.txt"]
    check = 'test "$(cat result.txt)" = "5"'
    calc_path = str(FIXTURES / "bad_docs" / "calc.py")

    # setup: copy the product file
    setup = [f"cp {calc_path} calc.py"]

    fix = build_fix(
        target_name="toy-bad-docs",
        cause=Cause.docs,
        description="Add --output flag to documented command",
        patch="- python3 calc.py 2 3\n+ python3 calc.py 2 3 --output result.txt",
        original_commands=original_cmds,
        fixed_commands=fixed_cmds,
        check_script=check,
        image="fake",
        setup_commands=setup,
    )

    assert fix.original_pass_count == 0
    assert fix.fixed_pass_count == 3
    assert fix.verdict == Verdict.proven


# --- A useless fix is not marked proven ---


def test_useless_fix_not_proven() -> None:
    """A fix that doesn't help stays 'failed'."""
    # Both original and fixed fail
    original_cmds = ["exit 1"]
    fixed_cmds = ["exit 1"]  # "fix" does nothing
    check = "test -s out.txt"

    fix = build_fix(
        target_name="test",
        cause=Cause.docs,
        description="Useless fix",
        patch="",
        original_commands=original_cmds,
        fixed_commands=fixed_cmds,
        check_script=check,
        image="fake",
    )

    assert fix.verdict == Verdict.failed


# --- Partial improvement ---


def test_partial_fix() -> None:
    """1/3 to 3/3 is partial (original isn't 0/3)."""
    # We can't easily make something pass 1/3, so test compute_verdict
    assert compute_verdict(1, 3) == Verdict.partial


# --- Fix cannot edit the hidden check ---


def test_fix_uses_original_check() -> None:
    """The check script passed to build_fix must be the original.
    We verify by using a check that the original fails but a weakened
    check would pass — the fix must use the strict check.
    """
    original_cmds = ["echo wrong > result.txt"]
    fixed_cmds = ["echo 5 > result.txt"]
    strict_check = 'test "$(cat result.txt)" = "5"'

    fix = build_fix(
        target_name="test",
        cause=Cause.docs,
        description="Fix output",
        patch="",
        original_commands=original_cmds,
        fixed_commands=fixed_cmds,
        check_script=strict_check,
        image="fake",
    )

    # Original writes "wrong", strict check fails -> 0/3
    assert fix.original_pass_count == 0
    # Fixed writes "5", strict check passes -> 3/3
    assert fix.fixed_pass_count == 3
    assert fix.verdict == Verdict.proven
