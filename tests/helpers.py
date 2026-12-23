"""Helpers for parsing the CLI report in tests."""

from __future__ import annotations

import re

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
