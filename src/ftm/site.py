"""Build the static site.

One page with headline finding + results table.
One page per published startup with replay, experiments, fix diff, raw counts.
A methods page with sample size, known limits, system-vs-me agreement.

Loads fast, works on a phone, no build step. Only publish:true targets.
"""

from __future__ import annotations

from pathlib import Path

from ftm.models import Target


def _html_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


CSS = """\
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:system-ui,-apple-system,sans-serif;line-height:1.6;
  color:#1a1a1a;max-width:48rem;margin:0 auto;padding:1rem}
h1{font-size:1.5rem;margin-bottom:0.5rem}
h2{font-size:1.2rem;margin:1.5rem 0 0.5rem;border-bottom:1px solid #ddd;
  padding-bottom:0.25rem}
table{width:100%;border-collapse:collapse;margin:1rem 0;font-size:0.9rem}
th,td{text-align:left;padding:0.4rem 0.6rem;border-bottom:1px solid #eee}
th{background:#f8f8f8;font-weight:600}
.pass{color:#16a34a}.fail{color:#dc2626}.partial{color:#d97706}
pre{background:#f4f4f4;padding:0.8rem;border-radius:4px;overflow-x:auto;
  font-size:0.85rem;margin:0.5rem 0}
.card{border:1px solid #e5e5e5;border-radius:6px;padding:1rem;margin:1rem 0}
a{color:#2563eb}
.note{color:#666;font-size:0.85rem;font-style:italic}
nav{margin:1rem 0;font-size:0.9rem}
nav a{margin-right:1rem}
footer{margin-top:2rem;padding-top:1rem;border-top:1px solid #eee;
  font-size:0.8rem;color:#888}
"""


def build_site(
    base_dir: str | Path,
    targets: list[Target],
    runs_data: dict | None = None,
    diagnoses_data: dict | None = None,
    fixes_data: dict | None = None,
    stats_data: dict | None = None,
) -> Path:
    """Build the static site. Returns the output directory path."""
    base = Path(base_dir)
    out = base / "site"
    out.mkdir(parents=True, exist_ok=True)

    # Filter to published targets only
    published = [t for t in targets if t.publish]

    # Build index page
    _build_index(out, published, runs_data, stats_data)

    # Build per-target pages
    for t in published:
        _build_target_page(
            out, t, runs_data, diagnoses_data, fixes_data,
        )

    # Build methods page
    _build_methods(out, stats_data)

    # Write CSS
    (out / "style.css").write_text(CSS)

    return out


def _wrap_page(title: str, body: str, extra_nav: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_html_escape(title)}</title>
<link rel="stylesheet" href="style.css">
</head>
<body>
<nav><a href="index.html">Home</a> <a href="methods.html">Methods</a>\
{extra_nav}</nav>
{body}
<footer>
Built by First Ten Minutes. Three runs is a small sample.
</footer>
</body>
</html>"""


def _build_index(
    out: Path,
    published: list[Target],
    runs_data: dict | None,
    stats_data: dict | None,
) -> None:
    parts = []
    parts.append("<h1>First Ten Minutes</h1>")
    parts.append(
        "<p>Can you get a developer tool working in ten minutes "
        "using only its docs?</p>"
    )

    if stats_data:
        total = stats_data.get("total_runs", 0)
        passed = stats_data.get("passed", 0)
        parts.append(
            f'<p class="card"><strong>{passed}/{total}</strong> attempts '
            f"succeeded across {len(published)} published startups.</p>"
        )

    # Results table
    parts.append("<h2>Results</h2>")
    parts.append(
        "<table><thead><tr>"
        "<th>Startup</th><th>Pass Rate</th><th>Cause</th><th>Fix</th>"
        "</tr></thead><tbody>"
    )
    for t in published:
        name = _html_escape(t.name)
        link = f'<a href="{t.name}.html">{name}</a>'
        parts.append(f"<tr><td>{link}</td>")
        parts.append("<td>—</td><td>—</td><td>—</td></tr>")
    parts.append("</tbody></table>")

    html = _wrap_page("First Ten Minutes", "\n".join(parts))
    (out / "index.html").write_text(html)


def _build_target_page(
    out: Path,
    target: Target,
    runs_data: dict | None,
    diagnoses_data: dict | None,
    fixes_data: dict | None,
) -> None:
    parts = []
    name = _html_escape(target.name)
    parts.append(f"<h1>{name}</h1>")
    parts.append(f"<p>{_html_escape(target.company)}</p>")
    parts.append(f"<p><strong>Goal:</strong> {_html_escape(target.goal)}</p>")

    parts.append("<h2>Attempts</h2>")
    parts.append('<p class="note">Detailed replay coming soon.</p>')

    parts.append("<h2>Diagnosis</h2>")
    parts.append('<p class="note">Experiments coming soon.</p>')

    parts.append("<h2>Fix</h2>")
    parts.append('<p class="note">Fix details coming soon.</p>')

    parts.append(
        '<p class="note">Three runs is a small sample — '
        "take these numbers as evidence, not proof.</p>"
    )

    html = _wrap_page(
        f"{name} — First Ten Minutes",
        "\n".join(parts),
    )
    (out / f"{target.name}.html").write_text(html)


def _build_methods(out: Path, stats_data: dict | None) -> None:
    parts = []
    parts.append("<h1>Methods</h1>")

    parts.append("<h2>How it works</h2>")
    parts.append(
        "<p>An agent gets a clean container, the product's docs, and one "
        "goal. It has four tools: read a doc page, run a shell command, "
        "write a file, and signal completion. A hidden check script "
        "(which the agent never sees) decides pass or fail.</p>"
    )

    parts.append("<h2>Sample size</h2>")
    parts.append(
        "<p>Each configuration is run three times. This is a small sample. "
        "We report raw counts alongside every percentage so you can judge "
        "for yourself.</p>"
    )

    parts.append("<h2>Known limits</h2>")
    parts.append("<ul>")
    parts.append(
        "<li>The agent cannot use a browser, so browser-only products "
        "are excluded.</li>"
    )
    parts.append(
        "<li>The container has internet access for installing packages, "
        "which means the agent could read source code. Tainted runs "
        "are detected and excluded.</li>"
    )
    parts.append(
        "<li>Products that require a credit card or paid account "
        "are excluded.</li>"
    )
    parts.append("</ul>")

    if stats_data and stats_data.get("agreement", {}).get("comparisons", 0):
        agr = stats_data["agreement"]
        parts.append("<h2>System vs. human agreement</h2>")
        parts.append(
            f"<p>The system and the human labeller agreed on the cause "
            f"{agr['matches']}/{agr['comparisons']} times "
            f"({agr['percent']}%). This number is published even when "
            f"it is bad.</p>"
        )

    html = _wrap_page("Methods — First Ten Minutes", "\n".join(parts))
    (out / "methods.html").write_text(html)
