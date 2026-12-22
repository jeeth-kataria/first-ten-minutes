"""Tests for sandbox.py and check.py.

Local tests run without Docker. Docker tests are marked @pytest.mark.docker.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from ftm.check import run_check
from ftm.sandbox import LocalSandbox, Sandbox, SandboxConfig, redact_secrets

FIXTURES = Path(__file__).parent / "fixtures" / "toys"


def make_config(**overrides) -> SandboxConfig:
    defaults = {"image": "python:3.12-slim"}
    defaults.update(overrides)
    return SandboxConfig(**defaults)


# ===== Local sandbox tests (no Docker needed) =====


class TestLocalSandboxLifecycle:
    def test_workdir_created_and_destroyed(self) -> None:
        config = make_config()
        sb = LocalSandbox(config)
        with sb:
            assert sb.workdir.exists()
            workdir = sb.workdir
        assert not workdir.exists()

    def test_destroyed_after_exception(self) -> None:
        config = make_config()
        sb = LocalSandbox(config)
        with pytest.raises(ValueError, match="boom"):
            with sb:
                workdir = sb.workdir
                raise ValueError("boom")
        assert not workdir.exists()

    def test_destroyed_after_timeout(self) -> None:
        config = make_config()
        sb = LocalSandbox(config)
        with sb:
            workdir = sb.workdir
            result = sb.exec("sleep 30", timeout_s=1)
            assert result.timed_out
        assert not workdir.exists()


class TestLocalSandboxExec:
    def test_basic_command(self) -> None:
        with LocalSandbox(make_config()) as sb:
            result = sb.exec("echo hello")
            assert result.exit_code == 0
            assert "hello" in result.output

    def test_command_timeout(self) -> None:
        with LocalSandbox(make_config()) as sb:
            result = sb.exec("sleep 30", timeout_s=1)
            assert result.timed_out
            assert result.exit_code == 124

    def test_failing_command(self) -> None:
        with LocalSandbox(make_config()) as sb:
            result = sb.exec("exit 42")
            assert result.exit_code == 42

    def test_env_vars_passed(self) -> None:
        config = make_config(env={"MY_VAR": "hello123"})
        with LocalSandbox(config) as sb:
            result = sb.exec("echo $MY_VAR")
            assert "hello123" in result.output


class TestLocalSandboxFiles:
    def test_write_file(self) -> None:
        with LocalSandbox(make_config()) as sb:
            sb.write_file("/work/test.txt", "hello world\n")
            result = sb.exec("cat test.txt")
            assert "hello world" in result.output

    def test_copy_in(self) -> None:
        with LocalSandbox(make_config()) as sb:
            sb.copy_in(str(FIXTURES / "good" / "docs.md"), "/work/docs.md")
            result = sb.exec("cat docs.md")
            assert "Greeter Quickstart" in result.output

    def test_write_file_to_tmp(self) -> None:
        with LocalSandbox(make_config()) as sb:
            sb.write_file("/tmp/check.sh", "#!/bin/sh\necho ok\n")
            # It shouldn't crash — file goes under workdir/.tmp/


class TestLocalNoStateLeak:
    def test_no_state_between_sandboxes(self) -> None:
        with LocalSandbox(make_config()) as sb1:
            sb1.exec("echo 'secret data' > secret.txt")
            r1 = sb1.exec("cat secret.txt")
            assert "secret data" in r1.output

        with LocalSandbox(make_config()) as sb2:
            r2 = sb2.exec("cat secret.txt 2>&1")
            assert r2.exit_code != 0
            assert "secret data" not in r2.output


# ===== Toy product tests with LocalSandbox =====


class TestToyProducts:
    def test_good_passes_check(self) -> None:
        with LocalSandbox(make_config()) as sb:
            sb.exec("echo '{\"name\": \"world\"}' > input.json")
            sb.exec(
                'python3 -c "'
                "import json; d=json.load(open('input.json')); "
                "open('out.txt','w').write(f'hello {d[\\\"name\\\"]}')"
                '"'
            )
            check = (FIXTURES / "good" / "check.sh").read_text()
            # Adapt check for local: replace /work/ with nothing (we're in workdir)
            local_check = check.replace("/work/", "")
            result = run_check(sb, local_check)
            assert result.exit_code == 0

    def test_bad_product_fails_check(self) -> None:
        with LocalSandbox(make_config()) as sb:
            sb.copy_in(str(FIXTURES / "bad_product" / "fmt.py"), "/work/fmt.py")
            sb.exec("echo 'some text' > input.txt")
            result = sb.exec("python3 fmt.py input.txt output.txt")
            assert result.exit_code != 0

            target_data = yaml.safe_load(
                (FIXTURES / "bad_product" / "target.yaml").read_text()
            )
            local_check = target_data["check"].replace("/work/", "")
            check_result = run_check(sb, local_check)
            assert check_result.exit_code != 0

    def test_bad_docs_commands_succeed_but_check_fails(self) -> None:
        with LocalSandbox(make_config()) as sb:
            sb.copy_in(str(FIXTURES / "bad_docs" / "calc.py"), "/work/calc.py")
            result = sb.exec("python3 calc.py 2 3")
            assert result.exit_code == 0
            assert "5" in result.output

            target_data = yaml.safe_load(
                (FIXTURES / "bad_docs" / "target.yaml").read_text()
            )
            local_check = target_data["check"].replace("/work/", "")
            check_result = run_check(sb, local_check)
            assert check_result.exit_code != 0

    def test_bad_agent_without_env_fails(self) -> None:
        with LocalSandbox(make_config()) as sb:
            sb.copy_in(str(FIXTURES / "bad_agent" / "logger.py"), "/work/logger.py")
            # Run without LOG_FORMAT=json (agent missed the warning)
            result = sb.exec('python3 logger.py "my first log" log.json')
            assert result.exit_code == 0

            target_data = yaml.safe_load(
                (FIXTURES / "bad_agent" / "target.yaml").read_text()
            )
            local_check = target_data["check"].replace("/work/", "")
            check_result = run_check(sb, local_check)
            assert check_result.exit_code != 0

    def test_bad_agent_with_env_passes(self) -> None:
        config = make_config(env={"LOG_FORMAT": "json"})
        with LocalSandbox(config) as sb:
            sb.copy_in(str(FIXTURES / "bad_agent" / "logger.py"), "/work/logger.py")
            result = sb.exec('python3 logger.py "my first log" log.json')
            assert result.exit_code == 0

            target_data = yaml.safe_load(
                (FIXTURES / "bad_agent" / "target.yaml").read_text()
            )
            local_check = target_data["check"].replace("/work/", "")
            check_result = run_check(sb, local_check)
            assert check_result.exit_code == 0


# ===== Redaction tests (pure logic, no sandbox) =====


class TestRedaction:
    def test_redact_secrets(self) -> None:
        text = "API key is sk-abc123 and token is tok-xyz789"
        secrets = ["sk-abc123", "tok-xyz789"]
        redacted = redact_secrets(text, secrets)
        assert "sk-abc123" not in redacted
        assert "tok-xyz789" not in redacted
        assert redacted == "API key is [REDACTED] and token is [REDACTED]"

    def test_redact_empty_secrets(self) -> None:
        text = "nothing to hide"
        assert redact_secrets(text, [""]) == text
        assert redact_secrets(text, []) == text

    def test_secret_in_command_output_redacted(self) -> None:
        fake_secret = "super-secret-key-12345"
        output = f"The key is {fake_secret}"
        redacted = redact_secrets(output, [fake_secret])
        assert fake_secret not in redacted
        assert "[REDACTED]" in redacted


# ===== Docker tests (skipped when Docker is not running) =====


@pytest.mark.docker
class TestDockerSandbox:
    def test_container_removed_after_normal_exit(self) -> None:
        import subprocess as sp

        config = make_config()
        sb = Sandbox(config)
        name = sb.name
        with sb:
            result = sb.exec("echo hello")
            assert result.exit_code == 0
        ps = sp.run(
            ["docker", "ps", "-a", "--filter", f"name={name}", "-q"],
            capture_output=True, text=True,
        )
        assert ps.stdout.strip() == ""

    def test_container_removed_after_exception(self) -> None:
        import subprocess as sp

        sb = Sandbox(make_config())
        name = sb.name
        with pytest.raises(ValueError):
            with sb:
                raise ValueError("boom")
        ps = sp.run(
            ["docker", "ps", "-a", "--filter", f"name={name}", "-q"],
            capture_output=True, text=True,
        )
        assert ps.stdout.strip() == ""

    def test_no_caps_no_privileged(self) -> None:
        import subprocess as sp

        with Sandbox(make_config()) as sb:
            caps = sp.run(
                ["docker", "inspect", "--format={{.HostConfig.CapDrop}}", sb.name],
                capture_output=True, text=True,
            )
            assert "ALL" in caps.stdout
            priv = sp.run(
                ["docker", "inspect", "--format={{.HostConfig.Privileged}}", sb.name],
                capture_output=True, text=True,
            )
            assert "false" in priv.stdout

    def test_no_state_leak(self) -> None:
        with Sandbox(make_config()) as sb1:
            sb1.exec("echo 'leak' > /work/leak.txt")
        with Sandbox(make_config()) as sb2:
            r = sb2.exec("cat /work/leak.txt 2>&1")
            assert r.exit_code != 0

    def test_command_timeout(self) -> None:
        with Sandbox(make_config()) as sb:
            result = sb.exec("sleep 30", timeout_s=2)
            assert result.timed_out

    def test_memory_limit(self) -> None:
        config = make_config(memory_limit="16m")
        with Sandbox(config) as sb:
            result = sb.exec(
                "python3 -c \"x = bytearray(100_000_000)\"", timeout_s=15,
            )
            assert result.exit_code != 0
