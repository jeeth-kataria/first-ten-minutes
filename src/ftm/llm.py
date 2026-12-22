"""Thin LLM client with provider/model from .env, fake client for tests, token and cost counting.

The real client calls the Anthropic API. The fake client returns scripted
responses for deterministic testing.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    text: str = ""
    tool_call: ToolCall | None = None
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Usage:
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cost_usd: float = 0.0

    def add(
        self, response: LLMResponse, cost_per_1k_input: float, cost_per_1k_output: float,
    ) -> None:
        self.total_input_tokens += response.input_tokens
        self.total_output_tokens += response.output_tokens
        self.total_cost_usd += (
            response.input_tokens * cost_per_1k_input / 1000
            + response.output_tokens * cost_per_1k_output / 1000
        )


# --- Tool definitions for the agent ---

AGENT_TOOLS = [
    {
        "name": "read_doc",
        "description": (
            "Read a documentation page from the snapshot. "
            "Only URLs in the snapshot are available."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "URL of the documentation page to read"},
            },
            "required": ["url"],
        },
    },
    {
        "name": "run",
        "description": "Run a shell command in the sandbox container.",
        "parameters": {
            "type": "object",
            "properties": {
                "cmd": {"type": "string", "description": "Shell command to execute"},
            },
            "required": ["cmd"],
        },
    },
    {
        "name": "write_file",
        "description": "Write a file in the sandbox container.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute path in the container"},
                "content": {"type": "string", "description": "File content to write"},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "finish",
        "description": "Signal that the attempt is complete.",
        "parameters": {
            "type": "object",
            "properties": {
                "summary": {
                    "type": "string",
                    "description": "Brief summary of what was accomplished",
                },
            },
            "required": ["summary"],
        },
    },
]


def build_system_prompt(goal: str, docs_start: str) -> str:
    """Build the system prompt for the agent. Never includes the hidden check."""
    return (
        "You are testing a developer tool's quickstart documentation. "
        "Your goal is:\n\n"
        f"{goal}\n\n"
        f"Start by reading the docs at: {docs_start}\n\n"
        "You have four tools:\n"
        "- read_doc(url): Read a documentation page (only snapshotted pages are available)\n"
        "- run(cmd): Run a shell command in a sandboxed container\n"
        "- write_file(path, content): Write a file in the container\n"
        "- finish(summary): Signal that you are done\n\n"
        "Follow the documentation exactly. Do not use prior knowledge of the product. "
        "If the docs say to do something, do it. If they don't mention it, don't assume it.\n"
        "Call finish() when you believe the goal is achieved, or when you are stuck."
    )


# --- Pricing (USD per 1K tokens) ---

PRICING: dict[str, tuple[float, float]] = {
    # (input, output) per 1K tokens
    "claude-sonnet-4-20250514": (0.003, 0.015),
    "claude-haiku-4-5-20251001": (0.001, 0.005),
    "claude-opus-4-6": (0.015, 0.075),
    "gpt-4o-mini": (0.00015, 0.0006),
    "fake": (0.0, 0.0),
}


def get_pricing(model: str) -> tuple[float, float]:
    return PRICING.get(model, (0.01, 0.03))  # conservative default


# --- Real LLM client (Anthropic) ---


class AnthropicClient:
    """Thin wrapper around the Anthropic API for tool use."""

    def __init__(self, model: str | None = None, api_key: str | None = None) -> None:
        import anthropic

        self.model = model or os.environ.get("LLM_MODEL", "claude-sonnet-4-20250514")
        key = api_key or os.environ.get("LLM_API_KEY", "")
        self.client = anthropic.Anthropic(api_key=key)

    def chat(
        self, messages: list[dict], system: str = "",
        tools: list[dict] | None = None,
    ) -> LLMResponse:
        # Convert our tool format to Anthropic's
        anthropic_tools = []
        for t in (tools or []):
            anthropic_tools.append({
                "name": t["name"],
                "description": t["description"],
                "input_schema": t["parameters"],
            })

        resp = self.client.messages.create(
            model=self.model,
            max_tokens=4096,
            system=system,
            messages=messages,
            tools=anthropic_tools if anthropic_tools else [],
        )

        text = ""
        tool_call = None
        for block in resp.content:
            if block.type == "text":
                text += block.text
            elif block.type == "tool_use":
                tool_call = ToolCall(name=block.name, arguments=block.input)

        return LLMResponse(
            text=text,
            tool_call=tool_call,
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
        )


# --- Fake LLM client (testing) ---


class FakeLLMClient:
    """Returns scripted responses for deterministic testing.

    Pass a list of LLMResponse objects. Each call to chat() pops the next one.
    """

    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = list(responses)
        self._call_count = 0
        self.model = "fake"

    def chat(
        self, messages: list[dict], system: str = "",
        tools: list[dict] | None = None,
    ) -> LLMResponse:
        if not self._responses:
            return LLMResponse(
                text="No more scripted responses",
                tool_call=ToolCall(name="finish", arguments={"summary": "out of responses"}),
                input_tokens=10,
                output_tokens=10,
            )
        self._call_count += 1
        return self._responses.pop(0)

    @property
    def call_count(self) -> int:
        return self._call_count
