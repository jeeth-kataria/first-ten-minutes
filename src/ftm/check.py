"""Run the hidden check inside a sandbox.

The check is a shell script from target.yaml. Exit code 0 means success.
The agent never sees the check script.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ftm.sandbox import ExecResult, LocalSandbox, Sandbox


def run_check(
    sandbox: Sandbox | LocalSandbox,
    check_script: str,
    timeout_s: int = 60,
) -> ExecResult:
    """Run the hidden check in the sandbox and return the result.

    Works with both Docker Sandbox and LocalSandbox.
    """
    # For LocalSandbox, run the script directly (paths are relative to workdir).
    # For Docker Sandbox, write to /tmp and run from there.
    # In both cases we just exec "sh -c <script>" which works everywhere.
    return sandbox.exec(f"sh -c {_shell_quote(check_script)}", timeout_s=timeout_s)


def _shell_quote(s: str) -> str:
    """Quote a string for safe use as a single shell argument."""
    return "'" + s.replace("'", "'\\''") + "'"
