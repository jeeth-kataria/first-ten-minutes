"""Draft a fix, apply it, rerun, give a verdict.

A docs fix is a patch to the snapshot. A product fix is a patch to a fork.
Never weaken the hidden check to get a pass.

Proof rule: run original and fixed 3x each, same day.
- proven: 0/3 -> 3/3
- partial: any other improvement
- failed: no improvement
"""

from __future__ import annotations

from ftm.check import run_check
from ftm.models import Cause, Fix, Verdict
from ftm.sandbox import LocalSandbox, SandboxConfig


def compute_verdict(original_passes: int, fixed_passes: int) -> Verdict:
    """Compute verdict from pass counts. Pure function."""
    if original_passes == 0 and fixed_passes == 3:
        return Verdict.proven
    if fixed_passes > original_passes:
        return Verdict.partial
    return Verdict.failed


def run_proof(
    commands: list[str],
    check_script: str,
    image: str,
    runs: int = 3,
    setup_commands: list[str] | None = None,
    env: dict[str, str] | None = None,
    timeout_s: int = 120,
) -> int:
    """Run commands N times and return how many pass the check."""
    passes = 0
    for _ in range(runs):
        config = SandboxConfig(image=image, timeout_s=timeout_s + 60, env=env or {})
        with LocalSandbox(config) as sb:
            for cmd in (setup_commands or []):
                sb.exec(cmd, timeout_s=30)
            for cmd in commands:
                result = sb.exec(cmd, timeout_s=timeout_s)
                if result.exit_code != 0:
                    break
            check = run_check(sb, check_script, timeout_s=timeout_s)
            if check.exit_code == 0:
                passes += 1
    return passes


def build_fix(
    target_name: str,
    cause: Cause,
    description: str,
    patch: str,
    original_commands: list[str],
    fixed_commands: list[str],
    check_script: str,
    image: str,
    setup_commands: list[str] | None = None,
    env: dict[str, str] | None = None,
    timeout_s: int = 120,
) -> Fix:
    """Run proof and build a Fix object.

    The check_script must be the original — never weaken it.
    """
    original_passes = run_proof(
        original_commands, check_script, image,
        setup_commands=setup_commands, env=env, timeout_s=timeout_s,
    )
    fixed_passes = run_proof(
        fixed_commands, check_script, image,
        setup_commands=setup_commands, env=env, timeout_s=timeout_s,
    )
    verdict = compute_verdict(original_passes, fixed_passes)

    return Fix(
        target=target_name,
        cause=cause,
        description=description,
        patch=patch,
        original_pass_count=original_passes,
        fixed_pass_count=fixed_passes,
        verdict=verdict,
    )
