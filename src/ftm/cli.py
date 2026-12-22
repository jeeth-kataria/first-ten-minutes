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

    # Find the latest snapshot
    snap_dir = Path("snapshots") / t.name
    if not snap_dir.exists():
        typer.echo("No snapshot found. Run `ftm snapshot` first.", err=True)
        raise typer.Exit(code=1)
    snap_files = sorted(snap_dir.glob("*.json"))
    if not snap_files:
        typer.echo("No snapshot found. Run `ftm snapshot` first.", err=True)
        raise typer.Exit(code=1)
    snap = load_snapshot(snap_files[-1])

    # Build env for container (product keys from .env, never LLM key)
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
                f"({len(result.steps)} steps, ${run.total_cost_usd:.4f})"
            )

            # Run the hidden check
            check_result = run_check(sb, t.check)
            run.check_exit_code = check_result.exit_code
            run.check_output = check_result.output
            if check_result.exit_code == 0:
                run.status = RunStatus.passed
                typer.echo("CHECK: PASSED")
            else:
                run.status = RunStatus.failed
                typer.echo(f"CHECK: FAILED (exit {check_result.exit_code})")

            if run.tainted:
                typer.echo("WARNING: Run is tainted")

        trace_path = save_trace(run, ".")
        typer.echo(f"Trace: {trace_path}")


@app.command()
def diagnose(
    target: Path = typer.Argument(..., help="Path to a target YAML file"),
) -> None:
    """Run diagnostic experiments on a failed target."""
    typer.echo("Not implemented yet.")
    raise typer.Exit(code=1)


@app.command()
def fix(
    target: Path = typer.Argument(..., help="Path to a target YAML file"),
) -> None:
    """Draft a fix, apply it, and rerun."""
    typer.echo("Not implemented yet.")
    raise typer.Exit(code=1)


@app.command()
def label(
    target: Path = typer.Argument(..., help="Path to a target YAML file"),
) -> None:
    """Label a failure by hand."""
    typer.echo("Not implemented yet.")
    raise typer.Exit(code=1)


@app.command()
def stats() -> None:
    """Show pass rates, causes, agreement and costs."""
    typer.echo("Not implemented yet.")
    raise typer.Exit(code=1)


@app.command()
def site() -> None:
    """Build the static site."""
    typer.echo("Not implemented yet.")
    raise typer.Exit(code=1)
