"""Diagnosis by experiment.

An LLM may suggest a cause. It cannot assign one. These experiments do:
1. Literal replay — run documented commands exactly, no agent.
2. Environment swap — repeat on other base images.
3. Version swap — repeat on previous release.
4. Minimal edit — change one thing and replay.

The cause comes from a plain Python decision function over experiment results.
"""

from __future__ import annotations

from dataclasses import dataclass

from ftm.check import run_check
from ftm.models import Cause, Diagnosis, Experiment
from ftm.sandbox import LocalSandbox, Sandbox, SandboxConfig


@dataclass
class DiagnosisConfig:
    image: str = "python:3.12-slim"
    alt_images: list[str] | None = None
    check_script: str = ""
    timeout_s: int = 120


def extract_commands(docs_markdown: str) -> list[str]:
    """Extract shell commands from markdown code blocks.

    Looks for ```bash or ``` blocks and extracts lines that look like
    shell commands (not comments or blank lines).
    """
    commands: list[str] = []
    in_block = False
    is_bash = False

    for line in docs_markdown.split("\n"):
        stripped = line.strip()
        if stripped.startswith("```"):
            if in_block:
                in_block = False
                is_bash = False
            else:
                in_block = True
                lang = stripped[3:].strip().lower()
                is_bash = lang in ("bash", "sh", "shell", "")
            continue
        if in_block and is_bash and stripped and not stripped.startswith("#"):
            commands.append(stripped)

    return commands


def run_literal_replay(
    commands: list[str],
    sandbox: Sandbox | LocalSandbox,
    check_script: str,
    setup_commands: list[str] | None = None,
    timeout_s: int = 120,
) -> Experiment:
    """Run documented commands exactly as written, then run the check."""
    # Run any setup commands first
    for cmd in (setup_commands or []):
        sandbox.exec(cmd, timeout_s=30)

    outputs = []
    for cmd in commands:
        result = sandbox.exec(cmd, timeout_s=timeout_s)
        outputs.append(f"$ {cmd}\n{result.output}")
        if result.exit_code != 0:
            break

    check = run_check(sandbox, check_script, timeout_s=timeout_s)
    passed = check.exit_code == 0

    return Experiment(
        kind="literal_replay",
        description="Run documented commands exactly as written",
        command="; ".join(commands),
        result="\n".join(outputs) + f"\nCheck: {'PASS' if passed else 'FAIL'}",
        passed=passed,
        rules_out=[Cause.agent] if not passed else [],
    )


def run_environment_swap(
    commands: list[str],
    alt_image: str,
    check_script: str,
    setup_commands: list[str] | None = None,
    timeout_s: int = 120,
) -> Experiment:
    """Repeat the literal replay on a different base image."""
    config = SandboxConfig(image=alt_image, timeout_s=timeout_s + 60)
    with LocalSandbox(config) as sb:
        for cmd in (setup_commands or []):
            sb.exec(cmd, timeout_s=30)

        for cmd in commands:
            result = sb.exec(cmd, timeout_s=timeout_s)
            if result.exit_code != 0:
                break

        check = run_check(sb, check_script, timeout_s=timeout_s)
        passed = check.exit_code == 0

    return Experiment(
        kind="environment_swap",
        description=f"Replay on {alt_image}",
        command="; ".join(commands),
        image=alt_image,
        result=f"Check: {'PASS' if passed else 'FAIL'}",
        passed=passed,
        rules_out=[Cause.environment] if not passed else [],
    )


def run_minimal_edit(
    commands: list[str],
    edit_description: str,
    edited_commands: list[str],
    sandbox: Sandbox | LocalSandbox,
    check_script: str,
    setup_commands: list[str] | None = None,
    timeout_s: int = 120,
) -> Experiment:
    """Change one thing (the suspected cause) and replay."""
    for cmd in (setup_commands or []):
        sandbox.exec(cmd, timeout_s=30)

    for cmd in edited_commands:
        result = sandbox.exec(cmd, timeout_s=timeout_s)
        if result.exit_code != 0:
            break

    check = run_check(sandbox, check_script, timeout_s=timeout_s)
    passed = check.exit_code == 0

    return Experiment(
        kind="minimal_edit",
        description=edit_description,
        command="; ".join(edited_commands),
        result=f"Check: {'PASS' if passed else 'FAIL'}",
        passed=passed,
        rules_out=[],
    )


# --- Decision function: cause from experiments ---


def decide_cause(experiments: list[Experiment]) -> tuple[Cause, Cause | None]:
    """Decide the cause based on experiment results.

    This is a plain Python function — no LLM call.
    Returns (primary_cause, secondary_cause).
    """
    if not experiments:
        return Cause.unclear, None

    replay = [e for e in experiments if e.kind == "literal_replay"]
    env_swaps = [e for e in experiments if e.kind == "environment_swap"]
    edits = [e for e in experiments if e.kind == "minimal_edit"]

    replay_passed = any(e.passed for e in replay)
    replay_failed = any(not e.passed for e in replay)
    env_passed = any(e.passed for e in env_swaps)
    env_failed = any(not e.passed for e in env_swaps)
    edit_passed = any(e.passed for e in edits)

    # If literal replay passes, the agent is likely at fault
    if replay_passed and not env_swaps and not edits:
        return Cause.agent, None

    # If replay fails but works on another image -> environment
    if replay_failed and env_passed:
        return Cause.environment, Cause.docs

    # If replay fails and env swap also fails -> not environment
    # If a minimal edit fixes it, look at what was edited
    if replay_failed and edit_passed:
        # Check if the edit was a docs fix or product fix
        for e in edits:
            desc_lower = e.description.lower()
            if "doc" in desc_lower or "command" in desc_lower:
                return Cause.docs, None
            if "product" in desc_lower or "bug" in desc_lower:
                return Cause.product, None
        return Cause.docs, None

    # If everything fails, it might be the product
    if replay_failed and env_failed:
        return Cause.product, None

    # If we can't separate causes
    return Cause.unclear, None


def build_diagnosis(
    target_name: str,
    experiments: list[Experiment],
) -> Diagnosis:
    """Build a Diagnosis from experiment results."""
    cause, secondary = decide_cause(experiments)
    summary_parts = []
    for e in experiments:
        status = "PASS" if e.passed else "FAIL"
        summary_parts.append(f"{e.kind} ({e.description}): {status}")

    return Diagnosis(
        target=target_name,
        cause=cause,
        secondary_cause=secondary,
        summary="; ".join(summary_parts),
        experiments=experiments,
    )
