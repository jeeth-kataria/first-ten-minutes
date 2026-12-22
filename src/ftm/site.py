"""Build the static site.

One page with headline finding + results table.
One page per published startup with replay, experiments, fix diff, raw counts.
A methods page with sample size, known limits, system-vs-me agreement.

Loads fast, works on a phone, no build step. Only publish:true targets.
"""

from __future__ import annotations

from pathlib import Path

from ftm.models import Target


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


CSS = """\
:root{
  --bg:#ffffff;--fg:#1a1a1a;--muted:#666;--border:#e5e5e5;
  --card-bg:#fafafa;--code-bg:#f4f4f5;--accent:#2563eb;
  --pass:#16a34a;--pass-bg:#dcfce7;--fail:#dc2626;--fail-bg:#fef2f2;
  --partial:#d97706;--partial-bg:#fef9c3;
  --diff-add:#dcfce7;--diff-del:#fef2f2;
  --diff-add-fg:#166534;--diff-del-fg:#991b1b;
}
@media(prefers-color-scheme:dark){:root{
  --bg:#0f172a;--fg:#e2e8f0;--muted:#94a3b8;--border:#334155;
  --card-bg:#1e293b;--code-bg:#1e293b;--accent:#60a5fa;
  --pass:#4ade80;--pass-bg:#14532d;--fail:#f87171;--fail-bg:#7f1d1d;
  --partial:#fbbf24;--partial-bg:#713f12;
  --diff-add:#14532d;--diff-del:#7f1d1d;
  --diff-add-fg:#bbf7d0;--diff-del-fg:#fecaca;
}}
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:system-ui,-apple-system,sans-serif;line-height:1.6;
  color:var(--fg);background:var(--bg);max-width:52rem;margin:0 auto;
  padding:1.5rem 1rem}
h1{font-size:1.6rem;margin-bottom:0.5rem;letter-spacing:-0.02em}
h2{font-size:1.15rem;margin:2rem 0 0.75rem;border-bottom:1px solid var(--border);
  padding-bottom:0.3rem;color:var(--fg)}
h3{font-size:1rem;margin:1.2rem 0 0.4rem}
p{margin:0.5rem 0}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}

/* Nav */
nav{display:flex;gap:1rem;padding:0.75rem 0;margin-bottom:1rem;
  border-bottom:1px solid var(--border);font-size:0.9rem}
nav a{font-weight:500}

/* Table */
.table-wrap{overflow-x:auto;margin:1rem 0}
table{width:100%;border-collapse:collapse;font-size:0.9rem}
th,td{text-align:left;padding:0.5rem 0.75rem;border-bottom:1px solid var(--border)}
th{background:var(--card-bg);font-weight:600;font-size:0.8rem;
  text-transform:uppercase;letter-spacing:0.04em;color:var(--muted)}

/* Badges */
.badge{display:inline-block;padding:0.15rem 0.5rem;border-radius:9999px;
  font-size:0.75rem;font-weight:600;letter-spacing:0.02em}
.badge-pass{color:var(--pass);background:var(--pass-bg)}
.badge-fail{color:var(--fail);background:var(--fail-bg)}
.badge-partial{color:var(--partial);background:var(--partial-bg)}

/* Cards */
.card{border:1px solid var(--border);border-radius:8px;padding:1.25rem;
  margin:1rem 0;background:var(--card-bg)}
.hero{text-align:center;padding:2rem 1rem;margin:1rem 0}
.hero .number{font-size:2.5rem;font-weight:700;letter-spacing:-0.03em}
.hero .label{font-size:0.9rem;color:var(--muted);margin-top:0.25rem}

/* Code & pre */
pre,code{font-family:'SF Mono',Monaco,Consolas,monospace;font-size:0.85rem}
pre{background:var(--code-bg);padding:0.8rem 1rem;border-radius:6px;
  overflow-x:auto;margin:0.5rem 0}
code{background:var(--code-bg);padding:0.1rem 0.3rem;border-radius:3px}

/* Diff */
.diff{margin:0.5rem 0;border-radius:6px;overflow:hidden;
  border:1px solid var(--border);font-size:0.85rem}
.diff-line{padding:0.2rem 0.75rem;font-family:monospace;white-space:pre-wrap}
.diff-add{background:var(--diff-add);color:var(--diff-add-fg)}
.diff-del{background:var(--diff-del);color:var(--diff-del-fg)}

/* Details/collapsible */
details{margin:0.75rem 0;border:1px solid var(--border);border-radius:6px;
  overflow:hidden}
summary{padding:0.6rem 1rem;cursor:pointer;font-weight:500;font-size:0.9rem;
  background:var(--card-bg);user-select:none}
summary:hover{background:var(--border)}
details[open] summary{border-bottom:1px solid var(--border)}
details .content{padding:0.75rem 1rem}

/* Note */
.note{color:var(--muted);font-size:0.85rem;font-style:italic}

/* Footer */
footer{margin-top:3rem;padding-top:1rem;border-top:1px solid var(--border);
  font-size:0.8rem;color:var(--muted);text-align:center}

/* Responsive */
@media(max-width:640px){
  body{padding:1rem 0.75rem}
  .hero .number{font-size:2rem}
  th,td{padding:0.4rem 0.5rem;font-size:0.8rem}
}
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

    published = [t for t in targets if t.publish]

    _build_index(out, published, runs_data, stats_data)
    for t in published:
        _build_target_page(out, t, runs_data, diagnoses_data, fixes_data)
    _build_methods(out, stats_data)
    (out / "style.css").write_text(CSS)

    return out


def _wrap_page(title: str, body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(title)}</title>
<link rel="stylesheet" href="style.css">
</head>
<body>
<nav>
<a href="index.html">Home</a>
<a href="methods.html">Methods</a>
</nav>
{body}
<footer>
Built by <strong>First Ten Minutes</strong> &middot;
Three runs is a small sample &mdash; raw counts shown everywhere.
</footer>
</body>
</html>"""


# --- Index page ---


def _build_index(
    out: Path,
    published: list[Target],
    runs_data: dict | None,
    stats_data: dict | None,
) -> None:
    parts: list[str] = []
    parts.append("<h1>First Ten Minutes</h1>")
    parts.append(
        "<p>Can a newcomer get from a product's public docs "
        "to a first working result in ten minutes?</p>"
    )

    # Hero stat
    if stats_data:
        total = stats_data.get("total_runs", 0)
        passed = stats_data.get("passed", 0)
        parts.append(
            '<div class="hero card">'
            f'<div class="number">{passed}/{total}</div>'
            f'<div class="label">attempts succeeded across '
            f"{len(published)} startups</div>"
            "</div>"
        )

    # Results table
    parts.append("<h2>Results</h2>")
    parts.append('<div class="table-wrap">')
    parts.append(
        "<table><thead><tr>"
        "<th>Startup</th><th>Company</th>"
        "<th>Pass Rate</th><th>Cause</th><th>Fix</th>"
        "</tr></thead><tbody>"
    )

    for t in published:
        name = _esc(t.name)
        link = f'<a href="{t.name}.html">{name}</a>'

        # Pull data if available
        t_runs = (runs_data or {}).get(t.name, {})
        pass_count = t_runs.get("passed", 0)
        total_count = t_runs.get("total", 0)
        if total_count > 0:
            rate = f"{pass_count}/{total_count}"
            badge = "badge-pass" if pass_count == total_count else "badge-fail"
            rate_html = f'<span class="badge {badge}">{rate}</span>'
        else:
            rate_html = '<span class="note">pending</span>'

        cause = (runs_data or {}).get(t.name, {}).get("cause", "")
        cause_html = f"<code>{_esc(cause)}</code>" if cause else "—"

        fix_verdict = (runs_data or {}).get(t.name, {}).get("verdict", "")
        if fix_verdict == "proven":
            fix_html = '<span class="badge badge-pass">proven</span>'
        elif fix_verdict == "partial":
            fix_html = '<span class="badge badge-partial">partial</span>'
        elif fix_verdict == "failed":
            fix_html = '<span class="badge badge-fail">failed</span>'
        else:
            fix_html = "—"

        parts.append(
            f"<tr><td>{link}</td><td>{_esc(t.company)}</td>"
            f"<td>{rate_html}</td><td>{cause_html}</td>"
            f"<td>{fix_html}</td></tr>"
        )

    parts.append("</tbody></table></div>")

    html = _wrap_page("First Ten Minutes", "\n".join(parts))
    (out / "index.html").write_text(html)


# --- Per-target page ---


def _build_target_page(
    out: Path,
    target: Target,
    runs_data: dict | None,
    diagnoses_data: dict | None,
    fixes_data: dict | None,
) -> None:
    parts: list[str] = []
    name = _esc(target.name)
    parts.append(f"<h1>{name}</h1>")
    parts.append(
        f'<p>{_esc(target.company)} &middot; '
        f'<a href="{_esc(target.repo)}">repo</a></p>'
    )
    parts.append(f"<p><strong>Goal:</strong> {_esc(target.goal)}</p>")

    # --- Attempts ---
    parts.append("<h2>Attempts</h2>")
    t_runs = (runs_data or {}).get(target.name, {})
    run_list = t_runs.get("runs", [])
    if run_list:
        for i, r in enumerate(run_list, 1):
            status = r.get("status", "unknown")
            badge = "badge-pass" if status == "passed" else "badge-fail"
            steps = r.get("steps", 0)
            cost = r.get("cost", 0)
            parts.append(
                f'<details><summary>Run {i}: '
                f'<span class="badge {badge}">{status}</span> '
                f"&mdash; {steps} steps, ${cost:.4f}</summary>"
                '<div class="content">'
            )
            for step in r.get("trace", []):
                tool = _esc(step.get("tool", ""))
                out_text = _esc(step.get("output", "")[:500])
                parts.append(f"<p><strong>{tool}</strong></p>")
                if out_text:
                    parts.append(f"<pre>{out_text}</pre>")
            parts.append("</div></details>")
    else:
        parts.append('<p class="note">No runs recorded yet.</p>')

    # --- Diagnosis ---
    parts.append("<h2>Diagnosis</h2>")
    diag = (diagnoses_data or {}).get(target.name)
    if diag:
        cause = diag.get("cause", "unclear")
        parts.append(
            f'<p>Primary cause: <code>{_esc(cause)}</code></p>'
        )
        exps = diag.get("experiments", [])
        if exps:
            parts.append("<h3>Experiments</h3>")
            for exp in exps:
                kind = _esc(exp.get("kind", ""))
                desc = _esc(exp.get("description", ""))
                passed = exp.get("passed", False)
                badge = "badge-pass" if passed else "badge-fail"
                label = "PASS" if passed else "FAIL"
                parts.append(
                    f'<details><summary>{kind}: {desc} '
                    f'<span class="badge {badge}">{label}</span>'
                    f"</summary>"
                    f'<div class="content"><pre>'
                    f'{_esc(exp.get("result", ""))}</pre>'
                    f"</div></details>"
                )
    else:
        parts.append('<p class="note">Diagnosis pending.</p>')

    # --- Fix ---
    parts.append("<h2>Fix</h2>")
    fix = (fixes_data or {}).get(target.name)
    if fix:
        verdict = fix.get("verdict", "")
        if verdict == "proven":
            badge = "badge-pass"
        elif verdict == "partial":
            badge = "badge-partial"
        else:
            badge = "badge-fail"

        orig = fix.get("original_pass_count", 0)
        fixed = fix.get("fixed_pass_count", 0)
        parts.append(
            f'<p>Verdict: <span class="badge {badge}">'
            f"{verdict}</span> &mdash; "
            f"{orig}/3 &rarr; {fixed}/3</p>"
        )
        parts.append(f"<p>{_esc(fix.get('description', ''))}</p>")

        patch = fix.get("patch", "")
        if patch:
            parts.append('<div class="diff">')
            for line in patch.split("\n"):
                if line.startswith("+"):
                    parts.append(
                        f'<div class="diff-line diff-add">{_esc(line)}</div>'
                    )
                elif line.startswith("-"):
                    parts.append(
                        f'<div class="diff-line diff-del">{_esc(line)}</div>'
                    )
                else:
                    parts.append(
                        f'<div class="diff-line">{_esc(line)}</div>'
                    )
            parts.append("</div>")
    else:
        parts.append('<p class="note">Fix pending.</p>')

    parts.append(
        '<p class="note">Three runs is a small sample &mdash; '
        "take these numbers as evidence, not proof.</p>"
    )

    html = _wrap_page(f"{name} — First Ten Minutes", "\n".join(parts))
    (out / f"{target.name}.html").write_text(html)


# --- Methods page ---


def _build_methods(out: Path, stats_data: dict | None) -> None:
    parts: list[str] = []
    parts.append("<h1>Methods</h1>")

    parts.append("<h2>How it works</h2>")
    parts.append(
        "<p>An agent gets a clean container, the product's docs, and one "
        "goal. It has four tools: read a doc page, run a shell command, "
        "write a file, and signal completion. A hidden check script "
        "(which the agent never sees) decides pass or fail.</p>"
    )

    parts.append(
        "<p>When the agent fails, the system runs experiments to find "
        "the cause: literal replay of documented commands, environment "
        "swaps across base images, and minimal edits. The cause comes "
        "from a plain decision function over experiment results — "
        "no LLM judges the outcome.</p>"
    )

    parts.append("<h2>Sample size</h2>")
    parts.append(
        "<p>Each configuration is run <strong>three times</strong>. "
        "This is a small sample. We report raw counts alongside every "
        "percentage so you can judge for yourself. A &ldquo;proven&rdquo; "
        "fix means 0/3 &rarr; 3/3, which a 70%-reliable fix achieves "
        "34% of the time by chance.</p>"
    )

    parts.append("<h2>Known limits</h2>")
    parts.append("<ul>")
    limits = [
        "The agent cannot use a browser, so browser-only products "
        "are excluded.",
        "The container has internet access for package installs. "
        "Commands that fetch product source are detected and flagged "
        "as <em>tainted</em>.",
        "Products requiring a credit card or paid account are excluded.",
        "The agent is told not to use prior knowledge, but enforcement "
        "is by prompt, not architecture.",
    ]
    for li in limits:
        parts.append(f"<li>{li}</li>")
    parts.append("</ul>")

    if stats_data and stats_data.get("agreement", {}).get("comparisons", 0):
        agr = stats_data["agreement"]
        parts.append("<h2>System vs. human agreement</h2>")
        parts.append(
            f"<p>The system and the human labeller agreed on the cause "
            f"<strong>{agr['matches']}/{agr['comparisons']}</strong> times "
            f"({agr['percent']}%). This number is published even when "
            f"it is bad.</p>"
        )

    parts.append("<h2>Reproducibility</h2>")
    parts.append(
        "<p>Every run is recorded with its model, image digest, "
        "docs snapshot hash, and full command trace. The <code>ftm</code> "
        "CLI can replay any run from its trace file.</p>"
    )

    html = _wrap_page("Methods — First Ten Minutes", "\n".join(parts))
    (out / "methods.html").write_text(html)
