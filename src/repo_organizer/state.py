"""Local, read-only inspection of one working tree using Git plumbing.

Shared by ``repo status`` and ``repo pull``. Nothing here accesses the network
or writes to the repository (``run_git`` sets ``GIT_OPTIONAL_LOCKS=0`` so
``git status`` does not refresh the index).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from git_common.git import run_git

# Checked in order; the first present marker names the operation.
_OPERATIONS = (
    ("rebase-merge", "rebasing"),
    ("rebase-apply/applying", "applying"),
    ("rebase-apply", "rebasing"),
    ("MERGE_HEAD", "merging"),
    ("CHERRY_PICK_HEAD", "cherry-picking"),
    ("REVERT_HEAD", "reverting"),
    ("BISECT_LOG", "bisecting"),
)


@dataclass
class RepoState:
    path: Path
    gitdir: Path
    branch: str | None = None  # None when HEAD is detached
    oid: str | None = None  # None for an unborn branch
    upstream: str | None = None  # short upstream name from git status
    ahead: int | None = None  # None when no upstream or upstream gone
    behind: int | None = None
    staged: int = 0
    unstaged: int = 0
    untracked: int = 0
    conflicted: int = 0
    operation: str | None = None
    # Remote details (only filled when requested).
    branch_remote: str | None = None
    branch_merge: str | None = None
    upstream_ref: str | None = None
    remote_head: str | None = None
    remote_url: str | None = None
    remote_mirror: bool = False

    @property
    def detached(self) -> bool:
        return self.branch is None

    @property
    def dirty(self) -> bool:
        return bool(self.staged or self.unstaged or self.conflicted)

    @property
    def state(self) -> str:
        if self.operation:
            return self.operation
        if self.conflicted:
            return "conflicted"
        if self.staged or self.unstaged:
            return "modified"
        if self.untracked:
            return "untracked"
        return "clean"

    @property
    def tracking(self) -> str:
        if self.detached:
            return "detached"
        if self.oid is None:
            return "no commits"
        if self.upstream is None:
            return "no upstream"
        if self.ahead is None or self.behind is None:
            return "upstream gone"
        if self.ahead and self.behind:
            return f"ahead {self.ahead}, behind {self.behind}"
        if self.ahead:
            return f"ahead {self.ahead}"
        if self.behind:
            return f"behind {self.behind}"
        return "up-to-date"


def _config(path: Path, *args: str) -> str | None:
    result = run_git(path, "config", *args, ok_codes=(0, 1))
    value = result.stdout.strip()
    return value if result.returncode == 0 and value else None


def parse_status(state: RepoState, output: str) -> None:
    """Fill ``state`` from ``git status --porcelain=v2 --branch -z`` output."""
    items = output.split("\0")
    i = 0
    while i < len(items):
        item = items[i]
        i += 1
        if not item:
            continue
        if item.startswith("# branch.oid "):
            value = item[len("# branch.oid ") :]
            state.oid = None if value == "(initial)" else value
        elif item.startswith("# branch.head "):
            value = item[len("# branch.head ") :]
            state.branch = None if value == "(detached)" else value
        elif item.startswith("# branch.upstream "):
            state.upstream = item[len("# branch.upstream ") :]
        elif item.startswith("# branch.ab "):
            ahead, behind = item[len("# branch.ab ") :].split()
            state.ahead, state.behind = int(ahead), -int(behind)
        elif item.startswith(("1 ", "2 ")):
            xy = item[2:4]
            state.staged += xy[0] != "."
            state.unstaged += xy[1] != "."
            if item.startswith("2 "):
                i += 1  # skip the original path of a rename/copy
        elif item.startswith("u "):
            state.conflicted += 1
        elif item.startswith("? "):
            state.untracked += 1


def _operation(gitdir: Path) -> str | None:
    for marker, name in _OPERATIONS:
        if (gitdir / marker).exists():
            return name
    return None


def inspect(path: Path, *, remote_details: bool = False) -> RepoState:
    gitdir = Path(run_git(path, "rev-parse", "--absolute-git-dir").stdout.strip())
    state = RepoState(path=path, gitdir=gitdir)
    out = run_git(
        path,
        "status",
        "--porcelain=v2",
        "--branch",
        "-z",
        "--untracked-files=normal",
        "--ignore-submodules=none",
    ).stdout
    parse_status(state, out)
    state.operation = _operation(gitdir)
    if remote_details and state.branch is not None:
        _remote_details(state)
    return state


def _remote_details(state: RepoState) -> None:
    path, branch = state.path, state.branch
    state.branch_remote = _config(path, "--get", f"branch.{branch}.remote")
    state.branch_merge = _config(path, "--get", f"branch.{branch}.merge")
    ref = f"refs/heads/{branch}"
    out = run_git(path, "for-each-ref", "--format=%(refname)%00%(upstream)", ref).stdout
    for line in out.splitlines():
        name, _, upstream = line.partition("\0")
        if name == ref:
            state.upstream_ref = upstream or None
    remote = state.branch_remote
    if remote and remote != ".":
        head = run_git(
            path, "symbolic-ref", "-q", f"refs/remotes/{remote}/HEAD", ok_codes=(0, 1)
        )
        state.remote_head = head.stdout.strip() or None
        state.remote_url = _config(path, "--get", f"remote.{remote}.url")
        mirror = _config(path, "--type=bool", "--get", f"remote.{remote}.mirror")
        state.remote_mirror = mirror == "true"
