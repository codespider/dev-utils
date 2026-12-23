"""``repo status``: an offline overview of every discovered repository."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from git_common.git import GitFailure, redact

from .discovery import Repository
from .state import inspect

HEADERS = ("Repository", "Branch", "State", "Tracking")
NOTE = (
    "Tracking reflects each repository's remote-tracking refs as of its last "
    "fetch; nothing was fetched."
)


@dataclass
class Row:
    repository: str
    branch: str
    state: str
    tracking: str
    error: str | None = None


def collect(repositories: list[Repository]) -> list[Row]:
    rows = []
    for repo in repositories:
        try:
            st = inspect(repo.path)
        except GitFailure as exc:
            rows.append(Row(repo.rel, "", "error", "", redact(str(exc))))
            continue
        branch = "(detached)" if st.detached else st.branch or ""
        rows.append(Row(repo.rel, branch, st.state, st.tracking))
    return rows


def _plural(n: int, word: str, plural: str | None = None) -> str:
    return f"{n} {word if n == 1 else plural or word + 's'}"


def render(rows: list[Row], emit: Callable[[str], None]) -> None:
    table = [HEADERS] + [(r.repository, r.branch, r.state, r.tracking) for r in rows]
    widths = [max(len(row[i]) for row in table) for i in range(len(HEADERS) - 1)]

    def line(cells: tuple[str, ...]) -> str:
        padded = [c.ljust(w) for c, w in zip(cells, widths, strict=False)]
        return "   ".join([*padded, cells[-1]]).rstrip()

    emit(line(HEADERS))
    emit("-" * max(len(line(r)) for r in table))
    for row in table[1:]:
        emit(line(row))
    errors = sum(r.error is not None for r in rows)
    clean = sum(r.state == "clean" for r in rows)
    not_clean = len(rows) - clean - errors
    emit("")
    emit(
        f"Summary: {_plural(len(rows), 'repository', 'repositories')}, "
        f"{clean} clean, {not_clean} not clean, {_plural(errors, 'error')}"
    )
    emit(NOTE)
