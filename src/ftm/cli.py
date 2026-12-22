"""CLI: ftm snapshot / attempt / diagnose / fix / label / stats / site / validate."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import typer

from ftm.models import Target

app = typer.Typer(help="First Ten Minutes — test developer tool quickstarts.")


@app.command()
def validate(
    target: Path = typer.Argument(..., help="Path to a target YAML file"),
) -> None:
    """Load a target YAML and report errors."""
    try:
        t = Target.from_yaml(target)
    except Exception as exc:
        typer.echo(f"INVALID: {exc}", err=True)
        raise typer.Exit(code=1)
    typer.echo(f"OK: {t.name} ({t.company})")


@app.command()
def snapshot(
    target: Path = typer.Argument(..., help="Path to a target YAML file"),
) -> None:
    """Save allowed doc pages as markdown."""
    from ftm.snapshot import save_snapshot, take_snapshot

    t = Target.from_yaml(target)
    typer.echo(f"Snapshotting docs for {t.name}...")
    snap = take_snapshot(t.name, t.docs_start, t.docs_allowed)
    path = save_snapshot(snap, ".")
    typer.echo(f"Saved {len(snap.pages)} pages -> {path}")


@app.command()
def attempt(
    target: Path = typer.Argument(..., help="Path to a target YAML file"),
    runs: int = typer.Option(1, help="Number of attempts to run"),
) -> None:
    """Run the agent against a target."""
    from ftm.agent import AttemptConfig, run_attempt, save_trace
    from ftm.check import run_check
    from ftm.llm import AnthropicClient
    from ftm.models import Run, RunStatus
    from ftm.sandbox import Sandbox, SandboxConfig
    from ftm.snapshot import load_snapshot

    t = Target.from_yaml(target)

    snap_dir = Path("snapshots") / t.name
    if not snap_dir.exists():
        typer.echo(
            "No snapshot found. Run `ftm snapshot` first.", err=True,
        )
        raise typer.Exit(code=1)
    snap_files = sorted(snap_dir.glob("*.json"))
    if not snap_files:
        typer.echo(
            "No snapshot found. Run `ftm snapshot` first.", err=True,
        )
        raise typer.Exit(code=1)
    snap = load_snapshot(snap_files[-1])

    product_env = {}
    for key in t.product_env:
        val = os.environ.get(key, "")
        if val:
            product_env[key] = val
    secrets = list(product_env.values())

    client = AnthropicClient()
    max_cost = float(os.environ.get("MAX_COST_PER_RUN", "0.25"))
    attempt_config = AttemptConfig(max_cost_usd=max_cost)

    for i in range(runs):
        run_id = uuid.uuid4().hex[:12]
        run = Run(run_id=run_id, target=t.name, model=client.model)
        sandbox_config = SandboxConfig(image=t.image, env=product_env)
        typer.echo(f"\n--- Run {i + 1}/{runs} ({run_id}) ---")

        with Sandbox(sandbox_config) as sb:
            result = run_attempt(
                run, client, sb, snap,
                goal=t.goal, docs_start=t.docs_start,
                secrets=secrets, config=attempt_config,
            )
            typer.echo(
                f"Agent: {result.stop_reason} "
                f"({len(result.steps)} steps, "
                f"${run.total_cost_usd:.4f})"
            )

            check_result = run_check(sb, t.check)
            run.check_exit_code = check_result.exit_code
            run.check_output = check_result.output
            if check_result.exit_code == 0:
                run.status = RunStatus.passed
                typer.echo("CHECK: PASSED")
            else:
                run.status = RunStatus.failed
                typer.echo(
                    f"CHECK: FAILED (exit {check_result.exit_code})",
                )

            if run.tainted:
                typer.echo("WARNING: Run is tainted")

        trace_path = save_trace(run, ".")
        typer.echo(f"Trace: {trace_path}")


@app.command()
def diagnose(
    target: Path = typer.Argument(..., help="Path to a target YAML file"),
) -> None:
    """Run diagnostic experiments on a failed target."""
    from ftm.diagnose import (
        build_diagnosis,
        extract_commands,
        run_environment_swap,
        run_literal_replay,
    )
    from ftm.sandbox import LocalSandbox, SandboxConfig

    t = Target.from_yaml(target)
    typer.echo(f"Diagnosing {t.name}...")

    # Load docs
    snap_dir = Path("snapshots") / t.name
    snap_files = sorted(snap_dir.glob("*.json")) if snap_dir.exists() else []
    if snap_files:
        from ftm.snapshot import load_snapshot

        snap = load_snapshot(snap_files[-1])
        docs_md = "\n\n".join(p.markdown for p in snap.pages)
    else:
        docs_md = ""

    commands = extract_commands(docs_md)
    if not commands:
        typer.echo("No commands found in docs. Cannot diagnose.", err=True)
        raise typer.Exit(code=1)

    typer.echo(f"Found {len(commands)} commands in docs")
    experiments = []

    # 1. Literal replay
    config = SandboxConfig(image=t.image, timeout_s=180)
    with LocalSandbox(config) as sb:
        exp = run_literal_replay(commands, sb, t.check)
        experiments.append(exp)
        status = "PASS" if exp.passed else "FAIL"
        typer.echo(f"Literal replay: {status}")

    # 2. Environment swap
    for alt in t.alt_images:
        exp = run_environment_swap(commands, alt, t.check)
        experiments.append(exp)
        status = "PASS" if exp.passed else "FAIL"
        typer.echo(f"Env swap ({alt}): {status}")

    diag = build_diagnosis(t.name, experiments)
    typer.echo(f"\nDiagnosis: {diag.cause.value}")
    if diag.secondary_cause:
        typer.echo(f"Secondary: {diag.secondary_cause.value}")
    typer.echo(f"Summary: {diag.summary}")


@app.command()
def fix(
    target: Path = typer.Argument(..., help="Path to a target YAML file"),
    fixed_cmd: str = typer.Option(
        ..., "--fixed-cmd", help="The corrected command string",
    ),
    description: str = typer.Option(
        "Fix from CLI", "--description", help="What the fix does",
    ),
) -> None:
    """Draft a fix, apply it, and rerun with proof."""
    from ftm.diagnose import extract_commands
    from ftm.fix import build_fix
    from ftm.models import Cause

    t = Target.from_yaml(target)

    # Extract original commands from snapshot
    snap_dir = Path("snapshots") / t.name
    snap_files = sorted(snap_dir.glob("*.json")) if snap_dir.exists() else []
    if snap_files:
        from ftm.snapshot import load_snapshot

        snap = load_snapshot(snap_files[-1])
        docs_md = "\n\n".join(p.markdown for p in snap.pages)
    else:
        typer.echo(
            "No snapshot found. Run `ftm snapshot` first.", err=True,
        )
        raise typer.Exit(code=1)

    original_cmds = extract_commands(docs_md)
    if not original_cmds:
        typer.echo("No commands found in docs.", err=True)
        raise typer.Exit(code=1)

    fixed_cmds = [fixed_cmd]
    typer.echo("Running proof: 3x original, 3x fixed...")

    result = build_fix(
        target_name=t.name,
        cause=Cause.docs,
        description=description,
        patch=f"- {'; '.join(original_cmds)}\n+ {fixed_cmd}",
        original_commands=original_cmds,
        fixed_commands=fixed_cmds,
        check_script=t.check,
        image=t.image,
    )

    typer.echo(
        f"Original: {result.original_pass_count}/3, "
        f"Fixed: {result.fixed_pass_count}/3"
    )
    typer.echo(f"Verdict: {result.verdict.value}")


@app.command()
def label(
    target: Path = typer.Argument(..., help="Path to a target YAML file"),
    run_id: str = typer.Option(
        ..., "--run-id", help="Run ID to label",
    ),
    cause: str = typer.Option(
        ..., "--cause",
        help="Cause: docs, product, environment, agent, unclear",
    ),
    reason: str = typer.Option(
        "", "--reason", help="One-line reason",
    ),
) -> None:
    """Label a failure by hand."""
    from ftm.label import save_label
    from ftm.models import Cause, Label

    t = Target.from_yaml(target)

    try:
        c = Cause(cause)
    except ValueError:
        valid = ", ".join(e.value for e in Cause)
        typer.echo(f"Invalid cause '{cause}'. Use: {valid}", err=True)
        raise typer.Exit(code=1)

    lb = Label(
        target=t.name,
        run_id=run_id,
        human_cause=c,
        reason=reason,
    )
    path = save_label(lb, ".")
    typer.echo(f"Label saved: {path}")


@app.command()
def stats() -> None:
    """Show pass rates, causes, agreement and costs."""
    from ftm.label import compute_stats, format_stats, load_labels, load_runs

    runs = load_runs(".")
    labels = load_labels(".")
    if not runs:
        typer.echo("No runs found.")
        raise typer.Exit(code=1)
    s = compute_stats(runs, labels)
    typer.echo(format_stats(s))


@app.command()
def site() -> None:
    """Build the static site."""
    from ftm.site import build_site

    # Load all published targets
    targets_dir = Path("targets")
    targets = []
    for f in sorted(targets_dir.glob("*.yaml")):
        if f.name.startswith("_"):
            continue
        try:
            t = Target.from_yaml(f)
            targets.append(t)
        except Exception:
            continue

    out = build_site(".", targets)
    published = sum(1 for t in targets if t.publish)
    typer.echo(f"Site built: {out}/ ({published} published targets)")
