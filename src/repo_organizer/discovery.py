"""Find Git working trees below a root using only the filesystem.

No Git process is started and nothing is written. The walk is bounded by
:data:`MAX_DEPTH`, never descends into a working tree or bare repository, never
follows symbolic links to directories, and skips hidden and dependency
directories.
"""

from __future__ import annotations

import enum
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path

MAX_DEPTH = 5
"""Deepest directory level (below the root) that can hold a repository."""

HIERARCHICAL_MIN_DEPTH = 3
"""``<host>/<namespace>/<name>`` is the shallowest hierarchical checkout."""

PRUNED_NAMES = frozenset(
    {"node_modules", "__pycache__", "site-packages", "bower_components"}
)

_DEPTHS = {
    "auto": (1, MAX_DEPTH),
    "flat": (1, 1),
    "hierarchical": (HIERARCHICAL_MIN_DEPTH, MAX_DEPTH),
}


class Kind(enum.Enum):
    WORKTREE = "worktree"
    BARE = "bare"
    BROKEN = "broken"
    OTHER = "other"


def _is_git_dir(path: str) -> bool:
    return os.path.isfile(os.path.join(path, "HEAD")) and (
        os.path.isdir(os.path.join(path, "objects"))
        or os.path.isfile(os.path.join(path, "commondir"))
    )


def _is_bare(path: str) -> bool:
    return (
        os.path.isfile(os.path.join(path, "HEAD"))
        and os.path.isdir(os.path.join(path, "objects"))
        and os.path.isdir(os.path.join(path, "refs"))
    )


def _read_gitdir_file(dotgit: str) -> str | None:
    try:
        with open(dotgit, encoding="utf-8", errors="surrogateescape") as fh:
            first = fh.readline(4096).strip()
    except OSError:
        return None
    if not first.startswith("gitdir:"):
        return None
    target = first[len("gitdir:") :].strip()
    if not target:
        return None
    return os.path.join(os.path.dirname(dotgit), target)


def classify(path: str | os.PathLike[str]) -> tuple[Kind, str]:
    """Classify a directory; the string explains a ``BROKEN`` result."""
    path = os.fspath(path)
    dotgit = os.path.join(path, ".git")
    try:
        st = os.stat(dotgit)
    except FileNotFoundError:
        return (Kind.BARE, "") if _is_bare(path) else (Kind.OTHER, "")
    except OSError:
        return Kind.OTHER, ""
    if stat.S_ISDIR(st.st_mode):
        if _is_git_dir(dotgit):
            return Kind.WORKTREE, ""
        return Kind.BROKEN, ".git directory is not a valid Git directory"
    if stat.S_ISREG(st.st_mode):
        target = _read_gitdir_file(dotgit)
        if target is None:
            return Kind.BROKEN, ".git file has no valid 'gitdir:' line"
        if _is_git_dir(target):
            return Kind.WORKTREE, ""
        return Kind.BROKEN, f".git file points to a missing Git directory: {target}"
    return Kind.BROKEN, ".git is neither a directory nor a file"


def is_working_tree(path: str | os.PathLike[str]) -> bool:
    return classify(path)[0] is Kind.WORKTREE


@dataclass(frozen=True)
class Repository:
    path: Path
    parts: tuple[str, ...]

    @property
    def rel(self) -> str:
        return "/".join(self.parts)


@dataclass
class Discovery:
    repositories: list[Repository] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def sort_key(parts: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    return tuple((p.casefold(), p) for p in parts)


def discover(root: Path, layout: str = "auto") -> Discovery:
    min_depth, max_depth = _DEPTHS[layout]
    result = Discovery()
    # real path -> (via_symlink, parts)
    found: dict[str, tuple[bool, tuple[str, ...]]] = {}
    stack: list[tuple[str, tuple[str, ...]]] = [(os.fspath(root), ())]
    while stack:
        directory, rel = stack.pop()
        try:
            with os.scandir(directory) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError as exc:
            result.warnings.append(
                f"cannot read {directory}: {exc.strerror or exc}; skipped"
            )
            continue
        for entry in entries:
            name = entry.name
            if name.startswith(".") or name in PRUNED_NAMES:
                continue
            try:
                via_symlink = entry.is_symlink()
                is_dir = entry.is_dir()
            except OSError:
                continue
            if not is_dir:
                continue
            parts = (*rel, name)
            depth = len(parts)
            path = entry.path
            kind, detail = classify(path)
            if kind is Kind.WORKTREE:
                if depth >= min_depth:
                    _record(found, os.path.realpath(path), via_symlink, parts)
                continue
            if kind is Kind.BROKEN:
                result.warnings.append(f"ignoring {path}: {detail}")
                continue
            if kind is Kind.BARE or via_symlink or depth >= max_depth:
                continue
            if os.path.exists(os.path.join(path, "pyvenv.cfg")):
                continue
            stack.append((path, parts))
    ordered = sorted(found.values(), key=lambda v: sort_key(v[1]))
    result.repositories = [Repository(root.joinpath(*p), p) for _, p in ordered]
    return result


def _record(
    found: dict[str, tuple[bool, tuple[str, ...]]],
    real: str,
    via_symlink: bool,
    parts: tuple[str, ...],
) -> None:
    current = found.get(real)
    candidate = (via_symlink, parts)
    if current is None or (via_symlink, sort_key(parts)) < (
        current[0],
        sort_key(current[1]),
    ):
        found[real] = candidate
