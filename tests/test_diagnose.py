"""Tests for diagnose.py — experiment running and cause decision function."""

from __future__ import annotations

from pathlib import Path

from ftm.diagnose import (
    build_diagnosis,
    decide_cause,
    extract_commands,
    run_literal_replay,
)
from ftm.models import Cause, Experiment
from ftm.sandbox import LocalSandbox, SandboxConfig

FIXTURES = Path(__file__).parent / "fixtures" / "toys"


def make_sandbox() -> LocalSandbox:
    return LocalSandbox(SandboxConfig(image="fake"))


# --- extract_commands ---


def test_extract_commands_from_bash_block() -> None:
    md = "# Quickstart\n\n```bash\necho hello\npip install foo\n```\n"
    cmds = extract_commands(md)
    assert cmds == ["echo hello", "pip install foo"]


def test_extract_commands_skips_comments() -> None:
    md = "```bash\n# this is a comment\necho hello\n```\n"
    cmds = extract_commands(md)
    assert cmds == ["echo hello"]


def test_extract_commands_from_bare_block() -> None:
    md = "```\necho hello\n```\n"
    cmds = extract_commands(md)
    assert cmds == ["echo hello"]


def test_extract_no_commands() -> None:
    md = "# No code here\n\nJust text.\n"
    cmds = extract_commands(md)
    assert cmds == []


# --- run_literal_replay ---


def test_literal_replay_good() -> None:
    """Good toy: documented commands pass the check."""
    docs = (FIXTURES / "good" / "docs.md").read_text()
    cmds = extract_commands(docs)
    # Adapt for local sandbox (no /work prefix since cwd is workdir)
    local_cmds = [c.replace("/work/", "") for c in cmds]
    check = 'grep -q "hello" out.txt'

    with make_sandbox() as sb:
        exp = run_literal_replay(local_cmds, sb, check)

    assert exp.passed
    assert exp.kind == "literal_replay"


def test_literal_replay_bad_docs() -> None:
    """Bad docs toy: documented commands run but check fails."""
    docs = (FIXTURES / "bad_docs" / "docs.md").read_text()
    cmds = extract_commands(docs)
    local_cmds = [c.replace("/work/", "") for c in cmds]

    with make_sandbox() as sb:
        # Copy the product file in
        sb.copy_in(str(FIXTURES / "bad_docs" / "calc.py"), "/work/calc.py")
        check = 'test "$(cat result.txt)" = "5"'
        exp = run_literal_replay(local_cmds, sb, check)

    assert not exp.passed


def test_literal_replay_bad_product() -> None:
    """Bad product toy: commands crash."""
    docs = (FIXTURES / "bad_product" / "docs.md").read_text()
    cmds = extract_commands(docs)
    local_cmds = [c.replace("/work/", "") for c in cmds]

    with make_sandbox() as sb:
        sb.copy_in(str(FIXTURES / "bad_product" / "fmt.py"), "/work/fmt.py")
        sb.exec("echo 'some text' > input.txt")
        check = "test -s output.txt"
        exp = run_literal_replay(local_cmds, sb, check)

    assert not exp.passed


# --- decide_cause: all branches ---


def test_decide_agent_cause() -> None:
    """Literal replay passes -> agent is at fault."""
    exps = [
        Experiment(
            kind="literal_replay",
            description="Replay",
            passed=True,
        )
    ]
    cause, secondary = decide_cause(exps)
    assert cause == Cause.agent


def test_decide_environment_cause() -> None:
    """Replay fails, env swap passes -> environment."""
    exps = [
        Experiment(kind="literal_replay", description="Replay", passed=False),
        Experiment(
            kind="environment_swap",
            description="alt image",
            passed=True,
        ),
    ]
    cause, secondary = decide_cause(exps)
    assert cause == Cause.environment
    assert secondary == Cause.docs


def test_decide_docs_cause() -> None:
    """Replay fails, minimal edit (docs fix) passes -> docs."""
    exps = [
        Experiment(kind="literal_replay", description="Replay", passed=False),
        Experiment(
            kind="minimal_edit",
            description="Fix the docs command to include --output",
            passed=True,
        ),
    ]
    cause, secondary = decide_cause(exps)
    assert cause == Cause.docs


def test_decide_product_cause() -> None:
    """Replay fails, minimal edit (bug fix) passes -> product."""
    exps = [
        Experiment(kind="literal_replay", description="Replay", passed=False),
        Experiment(
            kind="minimal_edit",
            description="Fix the product bug in fmt.py",
            passed=True,
        ),
    ]
    cause, secondary = decide_cause(exps)
    assert cause == Cause.product


def test_decide_product_all_fail() -> None:
    """Replay fails, env swap fails -> product."""
    exps = [
        Experiment(kind="literal_replay", description="Replay", passed=False),
        Experiment(
            kind="environment_swap",
            description="alt",
            passed=False,
        ),
    ]
    cause, secondary = decide_cause(exps)
    assert cause == Cause.product


def test_decide_unclear() -> None:
    """No experiments -> unclear."""
    cause, secondary = decide_cause([])
    assert cause == Cause.unclear


# --- build_diagnosis ---


def test_build_diagnosis() -> None:
    exps = [
        Experiment(
            kind="literal_replay",
            description="Replay",
            passed=True,
        )
    ]
    diag = build_diagnosis("toy-good", exps)
    assert diag.cause == Cause.agent
    assert diag.target == "toy-good"
    assert len(diag.experiments) == 1
    assert "PASS" in diag.summary
