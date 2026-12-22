"""Create, run in, and destroy one sandbox.

Two backends:
- Sandbox: Docker container with full security (production).
- LocalSandbox: temp directory with subprocess (tests without Docker).

Both share the same interface: create, exec, write_file, copy_in, destroy,
and work as context managers.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

# --- Defaults ---

DEFAULT_CPU_LIMIT = "1.0"
DEFAULT_MEMORY_LIMIT = "512m"
DEFAULT_PIDS_LIMIT = "256"
DEFAULT_TIMEOUT_S = 600  # 10 minutes


@dataclass
class SandboxConfig:
    image: str
    cpu_limit: str = DEFAULT_CPU_LIMIT
    memory_limit: str = DEFAULT_MEMORY_LIMIT
    pids_limit: str = DEFAULT_PIDS_LIMIT
    timeout_s: int = DEFAULT_TIMEOUT_S
    env: dict[str, str] = field(default_factory=dict)


@dataclass
class ExecResult:
    exit_code: int
    output: str
    timed_out: bool = False


class SandboxProtocol(Protocol):
    config: SandboxConfig
    name: str

    def create(self) -> str: ...
    def exec(self, cmd: str, timeout_s: int | None = None) -> ExecResult: ...
    def write_file(self, path: str, content: str) -> ExecResult: ...
    def copy_in(self, src_path: str, dest_path: str) -> None: ...
    def destroy(self) -> None: ...
    def __enter__(self) -> Any: ...
    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None: ...


# ---------------------------------------------------------------------------
# Docker sandbox (production)
# ---------------------------------------------------------------------------


class Sandbox:
    """Manages a single Docker container lifecycle.

    Every container gets:
    - No host mounts, no Docker socket, no --privileged
    - Dropped capabilities (all)
    - CPU, memory, pids and time limits
    - A /work directory as the working directory
    - Product env vars (but never the LLM key)

    The container is always removed, even on crash or timeout.
    """

    def __init__(self, config: SandboxConfig) -> None:
        self.config = config
        self.container_id: str | None = None
        self._name = f"ftm-{uuid.uuid4().hex[:12]}"

    @property
    def name(self) -> str:
        return self._name

    def create(self) -> str:
        cmd: list[str] = [
            "docker", "create",
            "--name", self._name,
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            f"--cpus={self.config.cpu_limit}",
            f"--memory={self.config.memory_limit}",
            f"--pids-limit={self.config.pids_limit}",
            "--network=bridge",
            "--workdir=/work",
        ]
        for key, value in self.config.env.items():
            cmd.extend(["-e", f"{key}={value}"])
        cmd.extend([self.config.image, "sleep", str(self.config.timeout_s + 30)])

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            raise RuntimeError(f"docker create failed: {result.stderr.strip()}")
        self.container_id = result.stdout.strip()

        subprocess.run(
            ["docker", "start", self._name],
            capture_output=True, text=True, timeout=30, check=True,
        )
        self.exec("mkdir -p /work", timeout_s=10)
        return self.container_id

    def exec(self, cmd: str, timeout_s: int | None = None) -> ExecResult:
        if self.container_id is None:
            raise RuntimeError("Container not created yet")
        timeout = timeout_s if timeout_s is not None else self.config.timeout_s
        docker_cmd = [
            "docker", "exec", "--workdir=/work", self._name, "sh", "-c", cmd,
        ]
        try:
            result = subprocess.run(
                docker_cmd, capture_output=True, text=True, timeout=timeout,
            )
            return ExecResult(
                exit_code=result.returncode,
                output=_truncate(result.stdout + result.stderr),
            )
        except subprocess.TimeoutExpired:
            return ExecResult(exit_code=124, output="Command timed out", timed_out=True)

    def write_file(self, path: str, content: str) -> ExecResult:
        import base64

        encoded = base64.b64encode(content.encode()).decode()
        return self.exec(f"echo '{encoded}' | base64 -d > {path}", timeout_s=10)

    def copy_in(self, src_path: str, dest_path: str) -> None:
        result = subprocess.run(
            ["docker", "cp", src_path, f"{self._name}:{dest_path}"],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode != 0:
            raise RuntimeError(f"docker cp failed: {result.stderr.strip()}")

    def image_digest(self) -> str:
        result = subprocess.run(
            ["docker", "inspect", "--format={{.Image}}", self._name],
            capture_output=True, text=True, timeout=10,
        )
        return result.stdout.strip() if result.returncode == 0 else ""

    def destroy(self) -> None:
        subprocess.run(
            ["docker", "rm", "-f", self._name],
            capture_output=True, text=True, timeout=30,
        )
        self.container_id = None

    def __enter__(self) -> Sandbox:
        self.create()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.destroy()


# ---------------------------------------------------------------------------
# Local sandbox (tests without Docker)
# ---------------------------------------------------------------------------


class LocalSandbox:
    """Runs commands in a temp directory. Same interface as Sandbox.

    Not secure — no real isolation. Used only for testing logic without Docker.
    """

    def __init__(self, config: SandboxConfig) -> None:
        self.config = config
        self._name = f"ftm-local-{uuid.uuid4().hex[:12]}"
        self._workdir: Path | None = None
        self._created = False

    @property
    def name(self) -> str:
        return self._name

    @property
    def workdir(self) -> Path:
        if self._workdir is None:
            raise RuntimeError("LocalSandbox not created yet")
        return self._workdir

    def create(self) -> str:
        self._workdir = Path(tempfile.mkdtemp(prefix="ftm-"))
        self._created = True
        return self._name

    def exec(self, cmd: str, timeout_s: int | None = None) -> ExecResult:
        if not self._created:
            raise RuntimeError("LocalSandbox not created yet")
        timeout = timeout_s if timeout_s is not None else self.config.timeout_s
        env = {**os.environ, **self.config.env}
        try:
            result = subprocess.run(
                ["sh", "-c", cmd],
                capture_output=True, text=True,
                timeout=timeout,
                cwd=self._workdir,
                env=env,
            )
            return ExecResult(
                exit_code=result.returncode,
                output=_truncate(result.stdout + result.stderr),
            )
        except subprocess.TimeoutExpired:
            return ExecResult(exit_code=124, output="Command timed out", timed_out=True)

    def write_file(self, path: str, content: str) -> ExecResult:
        # Resolve path: absolute stays absolute, relative goes under workdir
        p = Path(path)
        if not p.is_absolute():
            p = self.workdir / p
        else:
            # Map container-style /work/... to our temp dir
            if str(p).startswith("/work"):
                p = self.workdir / str(p)[6:]  # strip "/work/"
            elif str(p).startswith("/tmp"):
                p = self.workdir / ".tmp" / str(p)[5:]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return ExecResult(exit_code=0, output="")

    def copy_in(self, src_path: str, dest_path: str) -> None:
        src = Path(src_path)
        # Map dest_path the same way as write_file
        dp = Path(dest_path)
        if str(dp).startswith("/work"):
            dp = self.workdir / str(dp)[6:]
        elif not dp.is_absolute():
            dp = self.workdir / dp
        dp.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dp, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dp)

    def destroy(self) -> None:
        if self._workdir and self._workdir.exists():
            shutil.rmtree(self._workdir, ignore_errors=True)
        self._workdir = None
        self._created = False

    def __enter__(self) -> LocalSandbox:
        self.create()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.destroy()


# ---------------------------------------------------------------------------
# Shared utilities
# ---------------------------------------------------------------------------


def _truncate(text: str, max_chars: int = 50_000) -> str:
    if len(text) <= max_chars:
        return text
    half = max_chars // 2
    return text[:half] + f"\n... truncated ({len(text)} chars) ...\n" + text[-half:]


def redact_secrets(text: str, secrets: list[str]) -> str:
    """Replace any occurrence of secret values with [REDACTED]."""
    result = text
    for secret in secrets:
        if secret:
            result = result.replace(secret, "[REDACTED]")
    return result
