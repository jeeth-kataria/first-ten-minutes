"""Human labelling and stats.

ftm label: show trace with system cause hidden, ask for human cause,
reveal system answer after saving.

ftm stats: pass rate by startup, causes, proven fixes, agreement, total cost.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from ftm.models import Cause, Label, Run


def load_runs(base_dir: str | Path) -> list[Run]:
    """Load all runs from runs/ directory."""
    base = Path(base_dir) / "runs"
    runs = []
    if not base.exists():
        return runs
    for target_dir in sorted(base.iterdir()):
        if not target_dir.is_dir():
            continue
        for run_dir in sorted(target_dir.iterdir()):
            meta = run_dir / "run.json"
            if meta.exists():
                data = json.loads(meta.read_text())
                runs.append(Run(**data))
    return runs


def load_labels(base_dir: str | Path) -> list[Label]:
    """Load all labels from labels/ directory."""
    base = Path(base_dir) / "labels"
    labels = []
    if not base.exists():
        return labels
    for f in sorted(base.glob("*.json")):
        data = json.loads(f.read_text())
        labels.append(Label(**data))
    return labels


def save_label(label: Label, base_dir: str | Path) -> Path:
    """Save a label to labels/<target>_<run_id>.json."""
    base = Path(base_dir) / "labels"
    base.mkdir(parents=True, exist_ok=True)
    path = base / f"{label.target}_{label.run_id}.json"
    path.write_text(json.dumps(label.model_dump(), indent=2, default=str))
    return path


def compute_stats(
    runs: list[Run],
    labels: list[Label],
    diagnoses: dict[str, Cause] | None = None,
) -> dict:
    """Compute stats for display."""
    total_runs = len(runs)
    passed = sum(1 for r in runs if r.status == "passed")
    failed = sum(1 for r in runs if r.status == "failed")
    tainted = sum(1 for r in runs if r.tainted)
    total_cost = sum(r.total_cost_usd for r in runs)

    # Pass rate by target
    targets: dict[str, dict] = {}
    for r in runs:
        if r.target not in targets:
            targets[r.target] = {"passed": 0, "failed": 0, "total": 0}
        targets[r.target]["total"] += 1
        if r.status == "passed":
            targets[r.target]["passed"] += 1
        elif r.status == "failed":
            targets[r.target]["failed"] += 1

    # Cause counts from labels
    cause_counts = Counter(lb.human_cause for lb in labels)

    # Agreement between system and human
    agreements = 0
    comparisons = 0
    if diagnoses:
        for lb in labels:
            if lb.target in diagnoses:
                comparisons += 1
                if lb.human_cause == diagnoses[lb.target]:
                    agreements += 1

    agreement_pct = (
        round(agreements / comparisons * 100, 1) if comparisons > 0 else None
    )

    return {
        "total_runs": total_runs,
        "passed": passed,
        "failed": failed,
        "tainted": tainted,
        "total_cost_usd": round(total_cost, 4),
        "targets": targets,
        "cause_counts": dict(cause_counts),
        "agreement": {
            "matches": agreements,
            "comparisons": comparisons,
            "percent": agreement_pct,
        },
    }


def format_stats(stats: dict) -> str:
    """Format stats as a readable string."""
    lines = []
    lines.append("=== First Ten Minutes Stats ===\n")
    lines.append(
        f"Runs: {stats['total_runs']} "
        f"({stats['passed']} passed, {stats['failed']} failed, "
        f"{stats['tainted']} tainted)"
    )
    lines.append(f"Total cost: ${stats['total_cost_usd']:.4f}\n")

    lines.append("Pass rate by target:")
    for name, counts in sorted(stats["targets"].items()):
        rate = (
            f"{counts['passed']}/{counts['total']}"
            if counts["total"] > 0
            else "n/a"
        )
        lines.append(f"  {name}: {rate}")

    if stats["cause_counts"]:
        lines.append("\nCause counts (human labels):")
        for cause, count in sorted(stats["cause_counts"].items()):
            lines.append(f"  {cause}: {count}")

    agr = stats["agreement"]
    if agr["comparisons"] > 0:
        lines.append(
            f"\nSystem-human agreement: "
            f"{agr['matches']}/{agr['comparisons']} "
            f"({agr['percent']}%)"
        )

    return "\n".join(lines)
