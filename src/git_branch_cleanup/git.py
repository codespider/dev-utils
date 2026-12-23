"""Minimal, safe wrapper for running Git commands.

Every command is executed as an argument list (never through a shell) with an
explicit working directory and a timeout. Decisions are made only from exit
codes and structured output, never from Git's human-readable messages.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

LOCAL_TIMEOUT = 30.0
NETWORK_TIMEOUT = 120.0
MIN_GIT_VERSION = (2, 36)

_URL_USERINFO = re.compile(r"(?P<scheme>[A-Za-z][A-Za-z0-9+.\-]*://)[^/@\s]+@")
_VERSION = re.compile(r"^git version (\d+)\.(\d+)")


def redact(text: str) -> str:
    """Mask the user-information part of any URL (``scheme://user:pass@``)."""
    return _URL_USERINFO.sub(r"\g<scheme>***@", text)


def _subcommand(args: tuple[str, ...]) -> str:
    """Return the Git subcommand name, skipping leading ``-c key=value`` pairs."""
    i = 0
    while i < len(args):
        if args[i] == "-c":
            i += 2
            continue
        if args[i].startswith("-"):
            i += 1
            continue
        return args[i]
    return "git"


class GitFailure(Exception):
    """Base class for expected Git execution failures (reported without traceback)."""


class GitNotFound(GitFailure):
    def __init__(self) -> None:
        super().__init__(
            "Git could not be found. Install Git and ensure it is on PATH."
        )


class GitTimeout(GitFailure):
    def __init__(self, args: tuple[str, ...], timeout: float) -> None:
        self.args_ = args
        super().__init__(
            f"git {_subcommand(args)} timed out after {timeout:g} seconds."
        )


@dataclass(frozen=True)
class GitResult:
    args: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str


class GitError(GitFailure):
    def __init__(self, result: GitResult) -> None:
        self.result = result
        detail = redact(result.stderr.strip()) or "(no error output)"
        name = _subcommand(result.args)
        super().__init__(f"git {name} failed (exit {result.returncode}): {detail}")


def _environment() -> dict[str, str]:
    env = dict(os.environ)
    # Read-only commands must not take optional locks or refresh the index.
    env["GIT_OPTIONAL_LOCKS"] = "0"
    # Fail instead of hanging on an HTTPS credential prompt.
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def run_git(
    repo: Path,
    *args: str,
    timeout: float = LOCAL_TIMEOUT,
    ok_codes: tuple[int, ...] = (0,),
) -> GitResult:
    """Run ``git <args>`` in ``repo``.

    Raises :class:`GitError` when the exit code is not in ``ok_codes``.
    """
    argv = tuple(args)
    try:
        proc = subprocess.run(
            ["git", *argv],
            cwd=repo,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="surrogateescape",
            timeout=timeout,
            env=_environment(),
            check=False,
        )
    except FileNotFoundError as exc:
        if not Path(repo).is_dir():
            raise GitFailure(f"Directory does not exist: {repo}") from exc
        raise GitNotFound() from exc
    except subprocess.TimeoutExpired as exc:
        raise GitTimeout(argv, timeout) from exc
    result = GitResult(argv, proc.returncode, proc.stdout, proc.stderr)
    if proc.returncode not in ok_codes:
        raise GitError(result)
    return result


def parse_version(output: str) -> tuple[int, int] | None:
    match = _VERSION.match(output.strip())
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def check_version(cwd: Path) -> tuple[int, int]:
    """Ensure Git is available and at least :data:`MIN_GIT_VERSION`."""
    out = run_git(cwd, "version").stdout
    version = parse_version(out)
    required = ".".join(map(str, MIN_GIT_VERSION))
    if version is None:
        raise GitFailure(f"Could not determine the Git version from {out.strip()!r}.")
    if version < MIN_GIT_VERSION:
        found = ".".join(map(str, version))
        raise GitFailure(f"Git {required} or newer is required; found {found}.")
    return version
