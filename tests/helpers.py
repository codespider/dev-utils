"""Helpers for parsing the CLI report and for tests that need external tools."""

from __future__ import annotations

import os
import re
import shutil

import pytest

SECTIONS = ("Candidates", "Potential candidates", "Skipped", "Deleted", "Failed")


def rows(output: str) -> dict[str, tuple[str, str]]:
    """Map branch name -> (section, reason text) from a report."""
    result: dict[str, tuple[str, str]] = {}
    section = ""
    for line in output.splitlines():
        if not line.startswith(" ") and line.strip():
            section = next((s for s in SECTIONS if line.startswith(s)), "")
            continue
        m = re.match(r"^  (\S+)  +(.*)$", line)
        if m and section:
            result[m.group(1)] = (section, m.group(2))
    return result


def summary(output: str) -> str:
    lines = [ln for ln in output.splitlines() if ln.startswith("Summary:")]
    assert lines, output
    return lines[-1]


def ci_mode() -> bool:
    """True when the ``CI`` variable is set to anything but empty, false or 0."""
    return os.environ.get("CI", "").strip().lower() not in ("", "false", "0")


def require_tool(name: str, *, required_in_ci: bool) -> str:
    """Return the path of ``name``, or skip or fail the test when it is missing.

    A missing tool fails the test in CI mode when it is required there, so a
    misconfigured CI host cannot pass by silently skipping. Otherwise the test
    is skipped with a reason naming the tool.
    """
    path = shutil.which(name)
    if path is not None:
        return path
    if required_in_ci and ci_mode():
        pytest.fail(f"{name} is required in CI (CI is set) but is not installed")
    pytest.skip(f"{name} is not installed")
