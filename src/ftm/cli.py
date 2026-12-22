"""CLI: ftm snapshot / attempt / diagnose / fix / label / stats / site / validate."""

from pathlib import Path

import typer

from ftm.models import Target

app = typer.Typer(help="First Ten Minutes — test developer tool quickstarts.")


@app.command()
def validate(target: Path = typer.Argument(..., help="Path to a target YAML file")) -> None:
    """Load a target YAML and report errors."""
    try:
        t = Target.from_yaml(target)
    except Exception as exc:
        typer.echo(f"INVALID: {exc}", err=True)
        raise typer.Exit(code=1)
    typer.echo(f"OK: {t.name} ({t.company})")


@app.command()
def snapshot(target: Path = typer.Argument(..., help="Path to a target YAML file")) -> None:
    """Save allowed doc pages as markdown."""
    typer.echo("Not implemented yet.")
    raise typer.Exit(code=1)


@app.command()
def attempt(target: Path = typer.Argument(..., help="Path to a target YAML file")) -> None:
    """Run the agent against a target."""
    typer.echo("Not implemented yet.")
    raise typer.Exit(code=1)


@app.command()
def diagnose(target: Path = typer.Argument(..., help="Path to a target YAML file")) -> None:
    """Run diagnostic experiments on a failed target."""
    typer.echo("Not implemented yet.")
    raise typer.Exit(code=1)


@app.command()
def fix(target: Path = typer.Argument(..., help="Path to a target YAML file")) -> None:
    """Draft a fix, apply it, and rerun."""
    typer.echo("Not implemented yet.")
    raise typer.Exit(code=1)


@app.command()
def label(target: Path = typer.Argument(..., help="Path to a target YAML file")) -> None:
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
