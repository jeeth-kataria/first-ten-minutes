"""The attempt loop — an agent tries a quickstart with four tools.

No agent framework. Just a hand-written tool-use loop against an LLM client.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ftm.llm import (
    AGENT_TOOLS,
    ToolCall,
    Usage,
    build_system_prompt,
    get_pricing,
)
from ftm.models import Run, RunStatus, Step
from ftm.sandbox import LocalSandbox, Sandbox, redact_secrets
from ftm.snapshot import LocalSnapshot, Snapshot

# Patterns that suggest the agent is fetching product source/docs outside read_doc
TAINT_PATTERNS = [
    r"git\s+clone",
    r"curl\s+.*docs\.",
    r"wget\s+.*docs\.",
    r"curl\s+.*github\.com",
    r"wget\s+.*github\.com",
]

MAX_STEPS = 40
MAX_TIME_S = 600  # 10 minutes


@dataclass
class AttemptConfig:
    max_steps: int = MAX_STEPS
    max_time_s: int = MAX_TIME_S
    max_cost_usd: float = 0.25


@dataclass
class AttemptResult:
    run: Run
    steps: list[Step]
    finished: bool = False
    finish_summary: str = ""
    stop_reason: str = ""


def _is_tainted(cmd: str) -> bool:
    """Check if a shell command might be fetching product source/docs outside read_doc."""
    for pattern in TAINT_PATTERNS:
        if re.search(pattern, cmd, re.IGNORECASE):
            return True
    return False


def _handle_tool_call(
    tool_call: ToolCall,
    sandbox: Sandbox | LocalSandbox,
    snapshot: Snapshot | LocalSnapshot,
    secrets: list[str],
) -> tuple[str, Step]:
    """Execute a tool call and return (result_text, step)."""
    start = time.time()
    name = tool_call.name
    args = tool_call.arguments

    if name == "read_doc":
        url = args.get("url", "")
        page = snapshot.find_page(url)
        if page is None:
            output = f"Error: page not found in snapshot: {url}"
            exit_code = 1
        else:
            output = page.markdown
            exit_code = 0
        tainted = False

    elif name == "run":
        cmd = args.get("cmd", "")
        result = sandbox.exec(cmd)
        output = redact_secrets(result.output, secrets)
        exit_code = result.exit_code
        tainted = _is_tainted(cmd)

    elif name == "write_file":
        path = args.get("path", "")
        content = args.get("content", "")
        result = sandbox.write_file(path, content)
        output = f"Wrote {len(content)} bytes to {path}"
        exit_code = result.exit_code
        tainted = False

    elif name == "finish":
        summary = args.get("summary", "")
        output = f"Agent finished: {summary}"
        exit_code = 0
        tainted = False

    else:
        output = f"Unknown tool: {name}"
        exit_code = 1
        tainted = False

    elapsed = time.time() - start
    step = Step(
        index=0,  # will be set by caller
        tool=name,
        input=args,
        output=output,
        exit_code=exit_code,
        elapsed_s=round(elapsed, 2),
        tainted=tainted,
    )
    return output, step


def run_attempt(
    run: Run,
    llm_client: Any,
    sandbox: Sandbox | LocalSandbox,
    snapshot: Snapshot | LocalSnapshot,
    goal: str,
    docs_start: str,
    secrets: list[str] | None = None,
    config: AttemptConfig | None = None,
) -> AttemptResult:
    """Run one attempt: agent loop with tool calls until finish, limits, or error."""
    config = config or AttemptConfig()
    secrets = secrets or []
    usage = Usage()
    pricing = get_pricing(llm_client.model)

    system_prompt = build_system_prompt(goal, docs_start)
    messages: list[dict] = []

    result = AttemptResult(run=run, steps=[])
    start_time = time.time()

    for step_idx in range(config.max_steps):
        # Check time limit
        elapsed = time.time() - start_time
        if elapsed > config.max_time_s:
            result.stop_reason = "time_limit"
            run.status = RunStatus.timeout
            break

        # Check cost limit
        if usage.total_cost_usd > config.max_cost_usd:
            result.stop_reason = "cost_limit"
            run.status = RunStatus.error
            break

        # Call LLM
        try:
            response = llm_client.chat(
                messages=messages,
                system=system_prompt,
                tools=AGENT_TOOLS,
            )
        except Exception as e:
            result.stop_reason = f"llm_error: {e}"
            run.status = RunStatus.error
            break

        usage.add(response, *pricing)

        # No tool call — LLM just wants to talk
        if response.tool_call is None:
            messages.append({"role": "assistant", "content": response.text})
            # If the LLM says something without calling a tool, prompt it to use one
            messages.append({
                "role": "user",
                "content": (
                    "Please use one of your tools "
                    "(read_doc, run, write_file, or finish) to proceed."
                ),
            })
            continue

        tc = response.tool_call

        # Handle malformed tool calls
        if not isinstance(tc.arguments, dict):
            messages.append({"role": "assistant", "content": response.text})
            messages.append({
                "role": "user",
                "content": (
                    f"Tool call to {tc.name} had invalid arguments. "
                    "Please try again with valid JSON arguments."
                ),
            })
            continue

        # Execute the tool
        output, step = _handle_tool_call(tc, sandbox, snapshot, secrets)
        step.index = step_idx
        result.steps.append(step)
        run.steps.append(step)

        if step.tainted:
            run.tainted = True

        # Build messages for next turn
        messages.append({
            "role": "assistant",
            "content": response.text,
            "tool_calls": [{"name": tc.name, "arguments": tc.arguments}],
        })
        messages.append({
            "role": "user",
            "content": f"Tool result ({tc.name}):\n{output}",
        })

        # Check for finish
        if tc.name == "finish":
            result.finished = True
            result.finish_summary = tc.arguments.get("summary", "")
            result.stop_reason = "finished"
            break

    else:
        # Exhausted step limit
        result.stop_reason = "step_limit"
        run.status = RunStatus.error

    run.total_cost_usd = round(usage.total_cost_usd, 6)
    return result


def save_trace(run: Run, base_dir: str | Path) -> Path:
    """Save run trace as JSONL to runs/<target>/<run_id>/trace.jsonl."""
    base = Path(base_dir)
    out_dir = base / "runs" / run.target / run.run_id
    out_dir.mkdir(parents=True, exist_ok=True)

    trace_path = out_dir / "trace.jsonl"
    with open(trace_path, "w") as f:
        for step in run.steps:
            f.write(json.dumps(step.model_dump()) + "\n")

    # Also save run metadata
    meta_path = out_dir / "run.json"
    meta_path.write_text(json.dumps(run.model_dump(), indent=2, default=str))

    return trace_path
