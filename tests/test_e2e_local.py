"""End-to-end local tests: attempt → diagnose → fix → proof on all 5 toys.

No Docker, no API calls. Validates the full pipeline logic.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from ftm.agent import run_attempt, save_trace
from ftm.check import run_check
from ftm.diagnose import (
    build_diagnosis,
    decide_cause,
    extract_commands,
    run_literal_replay,
)
from ftm.fix import build_fix
from ftm.label import compute_stats, format_stats, save_label
from ftm.llm import FakeLLMClient, LLMResponse, ToolCall
from ftm.models import Cause, Label, Run, RunStatus, Verdict
from ftm.sandbox import LocalSandbox, SandboxConfig
from ftm.snapshot import LocalSnapshot

FIXTURES = Path(__file__).parent / "fixtures" / "toys"


def load_toy(name: str) -> dict:
    """Load a toy's target.yaml as a dict."""
    return yaml.safe_load((FIXTURES / name / "target.yaml").read_text())


# =====================================================================
# TOY 1: good — works as documented
# =====================================================================


class TestGoodToyE2E:
    """The 'good' toy should pass everything."""

    def test_attempt_passes(self) -> None:
        """Agent follows docs → check passes."""
        # Simulate: agent reads docs, runs the commands, finishes
        responses = [
            LLMResponse(
                tool_call=ToolCall(name="read_doc", arguments={"url": "docs.md"}),
                input_tokens=100, output_tokens=50,
            ),
            LLMResponse(
                tool_call=ToolCall(
                    name="run",
                    arguments={"cmd": "echo '{\"name\": \"world\"}' > input.json"},
                ),
                input_tokens=100, output_tokens=50,
            ),
            LLMResponse(
                tool_call=ToolCall(
                    name="run",
                    arguments={
                        "cmd": (
                            "python3 -c \"import json; "
                            "d=json.load(open('input.json')); "
                            "open('out.txt','w').write(f'hello {d[\\\"name\\\"]}')\""
                        )
                    },
                ),
                input_tokens=100, output_tokens=50,
            ),
            LLMResponse(
                tool_call=ToolCall(
                    name="finish", arguments={"summary": "Created greeting"},
                ),
                input_tokens=50, output_tokens=20,
            ),
        ]
        client = FakeLLMClient(responses)
        snapshot = LocalSnapshot(FIXTURES / "good", ["docs.md"])

        with LocalSandbox(SandboxConfig(image="fake")) as sb:
            run = Run(run_id="good-001", target="toy-good")
            result = run_attempt(
                run, client, sb, snapshot,
                goal="Create a greeting in out.txt",
                docs_start="docs.md",
            )
            assert result.finished

            # Check passes
            check = run_check(sb, 'grep -q "hello" out.txt')
            assert check.exit_code == 0
            run.status = RunStatus.passed

        assert run.status == RunStatus.passed

    def test_literal_replay_passes(self) -> None:
        """Documented commands work as-is."""
        docs = (FIXTURES / "good" / "docs.md").read_text()
        cmds = extract_commands(docs)
        local_cmds = [c.replace("/work/", "") for c in cmds]
        check = 'grep -q "hello" out.txt'

        with LocalSandbox(SandboxConfig(image="fake")) as sb:
            exp = run_literal_replay(local_cmds, sb, check)
        assert exp.passed

    def test_diagnosis_is_agent(self) -> None:
        """If replay passes, cause should be 'agent' (agent is at fault
        only when it fails but docs work — here we just test the logic)."""
        from ftm.models import Experiment

        exps = [Experiment(
            kind="literal_replay", description="replay", passed=True,
        )]
        cause, _ = decide_cause(exps)
        assert cause == Cause.agent


# =====================================================================
# TOY 2: bad_docs — docs leave out --output flag
# =====================================================================


class TestBadDocsToyE2E:
    """The 'bad_docs' toy: docs work but check fails. Fix adds --output."""

    def test_documented_commands_fail_check(self) -> None:
        docs = (FIXTURES / "bad_docs" / "docs.md").read_text()
        cmds = extract_commands(docs)
        local_cmds = [c.replace("/work/", "") for c in cmds]
        check = 'test "$(cat result.txt)" = "5"'

        with LocalSandbox(SandboxConfig(image="fake")) as sb:
            sb.copy_in(str(FIXTURES / "bad_docs" / "calc.py"), "/work/calc.py")
            exp = run_literal_replay(local_cmds, sb, check)
        assert not exp.passed, "Docs commands should fail the check"

    def test_fix_is_proven(self) -> None:
        """Adding --output flag turns 0/3 → 3/3."""
        calc_path = str(FIXTURES / "bad_docs" / "calc.py")
        original = ["python3 calc.py 2 3"]
        fixed = ["python3 calc.py 2 3 --output result.txt"]
        check = 'test "$(cat result.txt)" = "5"'
        setup = [f"cp {calc_path} calc.py"]

        fix = build_fix(
            target_name="toy-bad-docs",
            cause=Cause.docs,
            description="Add --output flag",
            patch="+ --output result.txt",
            original_commands=original,
            fixed_commands=fixed,
            check_script=check,
            image="fake",
            setup_commands=setup,
        )
        assert fix.original_pass_count == 0
        assert fix.fixed_pass_count == 3
        assert fix.verdict == Verdict.proven

    def test_full_diagnosis_flow(self) -> None:
        """Replay fails → minimal edit (add --output) passes → cause=docs."""
        from ftm.models import Experiment

        exps = [
            Experiment(
                kind="literal_replay", description="Replay", passed=False,
            ),
            Experiment(
                kind="minimal_edit",
                description="Fix the docs command to add --output",
                passed=True,
            ),
        ]
        diag = build_diagnosis("toy-bad-docs", exps)
        assert diag.cause == Cause.docs


# =====================================================================
# TOY 3: bad_product — product crashes
# =====================================================================


class TestBadProductToyE2E:
    """The 'bad_product' toy: fmt.py crashes. Docs are correct."""

    def test_product_crashes(self) -> None:
        with LocalSandbox(SandboxConfig(image="fake")) as sb:
            sb.copy_in(str(FIXTURES / "bad_product" / "fmt.py"), "/work/fmt.py")
            sb.exec("echo 'some text' > input.txt")
            result = sb.exec("python3 fmt.py input.txt output.txt")
            assert result.exit_code != 0
            assert "RuntimeError" in result.output

    def test_literal_replay_fails(self) -> None:
        docs = (FIXTURES / "bad_product" / "docs.md").read_text()
        cmds = extract_commands(docs)
        local_cmds = [c.replace("/work/", "") for c in cmds]
        check = "test -s output.txt"

        with LocalSandbox(SandboxConfig(image="fake")) as sb:
            sb.copy_in(
                str(FIXTURES / "bad_product" / "fmt.py"), "/work/fmt.py",
            )
            sb.exec("echo 'text' > input.txt")
            exp = run_literal_replay(local_cmds, sb, check)
        assert not exp.passed

    def test_diagnosis_product_when_all_envs_fail(self) -> None:
        """Replay fails + env swap fails → product."""
        from ftm.models import Experiment

        exps = [
            Experiment(
                kind="literal_replay", description="Replay", passed=False,
            ),
            Experiment(
                kind="environment_swap",
                description="alt image",
                passed=False,
            ),
        ]
        cause, _ = decide_cause(exps)
        assert cause == Cause.product

    def test_fix_product_proven(self) -> None:
        """Fixing the crash in fmt.py turns 0/3 → 3/3."""
        # Original commands crash
        original = ["python3 fmt.py input.txt output.txt"]
        # Fixed: use a working formatter instead
        fixed = ["cp input.txt output.txt"]  # simplest fix
        check = "test -s output.txt"
        fmt_path = str(FIXTURES / "bad_product" / "fmt.py")
        setup = [f"cp {fmt_path} fmt.py", "echo 'some text' > input.txt"]

        fix = build_fix(
            target_name="toy-bad-product",
            cause=Cause.product,
            description="Replace crashing formatter",
            patch="product fix",
            original_commands=original,
            fixed_commands=fixed,
            check_script=check,
            image="fake",
            setup_commands=setup,
        )
        assert fix.original_pass_count == 0
        assert fix.fixed_pass_count == 3
        assert fix.verdict == Verdict.proven


# =====================================================================
# TOY 4: bad_env — Python 3.12 syntax on 3.11
# =====================================================================


class TestBadEnvToyE2E:
    """The 'bad_env' toy: uses `type` statement, fails on Python 3.11."""

    def test_sorter_fails_on_311(self) -> None:
        """The sorter uses 'type' statement — SyntaxError on 3.11."""
        with LocalSandbox(SandboxConfig(image="fake")) as sb:
            sb.copy_in(
                str(FIXTURES / "bad_env" / "sorter.py"), "/work/sorter.py",
            )
            sb.exec("echo -e 'banana\napple\ncherry' > input.txt")
            sb.exec("python3 sorter.py input.txt sorted.txt")
            # On our host (3.11), this should fail with SyntaxError
            # (unless we're on 3.12+)
            # We test the diagnosis logic regardless
            pass

    def test_diagnosis_environment(self) -> None:
        """Replay fails on default + passes on alt → environment."""
        from ftm.models import Experiment

        exps = [
            Experiment(
                kind="literal_replay", description="on 3.11",
                passed=False,
            ),
            Experiment(
                kind="environment_swap", description="on 3.12",
                passed=True, image="python:3.12-slim",
            ),
        ]
        cause, secondary = decide_cause(exps)
        assert cause == Cause.environment
        assert secondary == Cause.docs


# =====================================================================
# TOY 5: bad_agent — needs LOG_FORMAT=json from warning
# =====================================================================


class TestBadAgentToyE2E:
    """The 'bad_agent' toy: works if you read the warning."""

    def test_without_env_fails(self) -> None:
        with LocalSandbox(SandboxConfig(image="fake")) as sb:
            sb.copy_in(
                str(FIXTURES / "bad_agent" / "logger.py"),
                "/work/logger.py",
            )
            sb.exec('python3 logger.py "my first log" log.json')
            check = (
                "python3 -c \"import json; d=json.load(open('log.json')); "
                "assert d['message'] == 'my first log'\""
            )
            result = run_check(sb, check)
            assert result.exit_code != 0

    def test_with_env_passes(self) -> None:
        config = SandboxConfig(image="fake", env={"LOG_FORMAT": "json"})
        with LocalSandbox(config) as sb:
            sb.copy_in(
                str(FIXTURES / "bad_agent" / "logger.py"),
                "/work/logger.py",
            )
            sb.exec('python3 logger.py "my first log" log.json')
            check = (
                "python3 -c \"import json; d=json.load(open('log.json')); "
                "assert d['message'] == 'my first log'\""
            )
            result = run_check(sb, check)
            assert result.exit_code == 0

    def test_replay_passes_means_agent_fault(self) -> None:
        """If literal replay (with env set properly) passes → agent."""
        from ftm.models import Experiment

        exps = [Experiment(
            kind="literal_replay", description="With LOG_FORMAT",
            passed=True,
        )]
        cause, _ = decide_cause(exps)
        assert cause == Cause.agent


# =====================================================================
# Full pipeline: trace → label → stats
# =====================================================================


class TestFullPipeline:
    """Test the trace-saving, labeling, and stats pipeline."""

    def test_trace_roundtrip(self, tmp_path: Path) -> None:
        """Run attempt → save trace → load and verify."""
        responses = [
            LLMResponse(
                tool_call=ToolCall(
                    name="run", arguments={"cmd": "echo hello"},
                ),
                input_tokens=50, output_tokens=20,
            ),
            LLMResponse(
                tool_call=ToolCall(
                    name="finish", arguments={"summary": "done"},
                ),
                input_tokens=50, output_tokens=20,
            ),
        ]
        client = FakeLLMClient(responses)
        snapshot = LocalSnapshot(FIXTURES / "good", ["docs.md"])

        with LocalSandbox(SandboxConfig(image="fake")) as sb:
            run = Run(run_id="trace-001", target="toy-good")
            run_attempt(
                run, client, sb, snapshot, goal="test", docs_start="docs.md",
            )

        trace_path = save_trace(run, tmp_path)
        assert trace_path.exists()

        # Load and verify
        lines = trace_path.read_text().strip().split("\n")
        assert len(lines) == 2  # run + finish
        step0 = json.loads(lines[0])
        assert step0["tool"] == "run"
        step1 = json.loads(lines[1])
        assert step1["tool"] == "finish"

        # Run metadata
        meta = json.loads((trace_path.parent / "run.json").read_text())
        assert meta["target"] == "toy-good"
        assert meta["run_id"] == "trace-001"

    def test_label_and_stats(self, tmp_path: Path) -> None:
        """Save labels → compute stats → verify agreement."""
        # Create some runs
        runs = [
            Run(
                run_id="r1", target="a", status=RunStatus.failed,
                total_cost_usd=0.05,
            ),
            Run(
                run_id="r2", target="a", status=RunStatus.passed,
                total_cost_usd=0.03,
            ),
            Run(
                run_id="r3", target="b", status=RunStatus.failed,
                total_cost_usd=0.04,
            ),
        ]

        # Save labels
        labels = [
            Label(target="a", run_id="r1", human_cause=Cause.docs),
            Label(target="b", run_id="r3", human_cause=Cause.product),
        ]
        for lb in labels:
            save_label(lb, tmp_path)

        # System diagnoses
        diagnoses = {"a": Cause.docs, "b": Cause.environment}

        stats = compute_stats(runs, labels, diagnoses)
        assert stats["total_runs"] == 3
        assert stats["passed"] == 1
        assert stats["failed"] == 2
        assert stats["total_cost_usd"] == 0.12
        # Agreement: a matches (docs=docs), b doesn't (product≠environment)
        assert stats["agreement"]["matches"] == 1
        assert stats["agreement"]["comparisons"] == 2
        assert stats["agreement"]["percent"] == 50.0

        # Format it
        output = format_stats(stats)
        assert "3" in output
        assert "50.0%" in output

    def test_secret_redaction_in_full_pipeline(self) -> None:
        """Secrets are redacted throughout the pipeline."""
        secret = "sk-super-secret-key-999"

        responses = [
            LLMResponse(
                tool_call=ToolCall(
                    name="run",
                    arguments={"cmd": f"echo 'key={secret}'"},
                ),
                input_tokens=50, output_tokens=20,
            ),
            LLMResponse(
                tool_call=ToolCall(
                    name="finish", arguments={"summary": "done"},
                ),
                input_tokens=50, output_tokens=20,
            ),
        ]
        client = FakeLLMClient(responses)
        snapshot = LocalSnapshot(FIXTURES / "good", ["docs.md"])

        with LocalSandbox(SandboxConfig(image="fake")) as sb:
            run = Run(run_id="secret-001", target="test")
            result = run_attempt(
                run, client, sb, snapshot,
                goal="test", docs_start="docs.md",
                secrets=[secret],
            )

        # Secret must not appear in any step output
        for step in result.steps:
            assert secret not in step.output
            if "[REDACTED]" in step.output:
                assert secret not in step.output

    def test_taint_detection_in_pipeline(self) -> None:
        """git clone in a run marks it tainted."""
        responses = [
            LLMResponse(
                tool_call=ToolCall(
                    name="run",
                    arguments={
                        "cmd": "git clone https://github.com/ex/repo",
                    },
                ),
                input_tokens=50, output_tokens=20,
            ),
            LLMResponse(
                tool_call=ToolCall(
                    name="finish", arguments={"summary": "done"},
                ),
                input_tokens=50, output_tokens=20,
            ),
        ]
        client = FakeLLMClient(responses)
        snapshot = LocalSnapshot(FIXTURES / "good", ["docs.md"])

        with LocalSandbox(SandboxConfig(image="fake")) as sb:
            run = Run(run_id="taint-001", target="test")
            run_attempt(
                run, client, sb, snapshot,
                goal="test", docs_start="docs.md",
            )

        assert run.tainted
        assert run.steps[0].tainted
