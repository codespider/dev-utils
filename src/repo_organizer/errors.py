"""Expected failures, mapped to exit statuses by the CLI (no tracebacks)."""

from __future__ import annotations


class UsageProblem(Exception):
    """Invalid invocation or configuration; nothing was touched (exit 2)."""


class OperationFailed(Exception):
    """An operation was attempted or a precondition about disk state failed (exit 1)."""
