"""``repo pull``: fast-forward eligible repositories, one at a time.

Per repository (design D8): local eligibility -> verify the remote's default
branch (``ls-remote --symref``) -> fetch only the upstream branch -> revalidate
-> ``merge --ff-only --no-overwrite-ignore`` of the fetched commit. ``--dry-run``
stops after the local eligibility check and never touches the network.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import NoReturn

from git_common.git import NETWORK_TIMEOUT, GitFailure, redact, run_git

from .discovery import Repository
from .state import RepoState, inspect

UPDATED = "UPDATED"
UNCHANGED = "UNCHANGED"
SKIPPED = "SKIPPED"
FAILED = "FAILED"
ELIGIBLE = "ELIGIBLE"
INTERRUPTED = "INTERRUPTED"

_SYMREF = re.compile(r"^ref: refs/heads/(\S+)\tHEAD$", re.M)


class Skip(Exception):
    """Policy-based skip: the repository is left alone by design."""


class Fail(Exception):
    """An attempted operation failed or the repository changed underneath us."""


@dataclass(frozen=True)
class Plan:
    """Everything that must still hold immediately before the fast-forward."""

    branch: str
    oid: str
    remote: str
    default: str
    upstream_ref: str
    remote_url: str | None

    @property
    def tracking_ref(self) -> str:
        return f"refs/remotes/{self.remote}/{self.default}"


def _skip(reason: str) -> NoReturn:
    raise Skip(reason)


def _require(cond: bool, reason: str) -> None:
    if not cond:
        _skip(reason)


def plan_update(st: RepoState) -> Plan:
    """Decide local eligibility; raise :class:`Skip` with a reason otherwise."""
    _require(st.operation is None, f"{st.operation} in progress")
    if st.branch is None:
        _skip("detached HEAD")
    if st.oid is None:
        _skip("no commits yet")
    _require(not st.dirty, "dirty working tree (uncommitted changes)")
    _require(not st.untracked, "untracked files present")
    branch = st.branch
    remote = st.branch_remote
    if not (remote and st.branch_merge):
        _skip(f"no upstream configured for '{branch}'")
    _require(remote != ".", f"'{branch}' tracks a local branch, not a remote")
    _require(not st.remote_mirror, f"remote '{remote}' is configured as a mirror")
    prefix = f"refs/remotes/{remote}/"
    merge = st.branch_merge
    if st.upstream_ref is None or not st.upstream_ref.startswith(prefix):
        _skip(f"fetch refspec of remote '{remote}' does not map {merge} to {prefix}*")
    if st.remote_head is None:
        _skip(
            f"default branch of remote '{remote}' unknown "
            f"(run: git remote set-head {remote} --auto)"
        )
    _require(
        st.remote_head.startswith(prefix),
        f"refs/remotes/{remote}/HEAD points outside {prefix}*",
    )
    default = st.remote_head[len(prefix) :]
    _require(
        branch == default,
        f"on '{branch}', not the default branch '{default}' of '{remote}'",
    )
    _require(
        st.upstream_ref == prefix + default and merge == f"refs/heads/{default}",
        f"'{branch}' does not track {remote}/{default}",
    )
    _require(st.ahead is not None, f"upstream {remote}/{default} is gone")
    return Plan(branch, st.oid, remote, default, st.upstream_ref, st.remote_url)


def evaluate(path: Path) -> Plan:
    return plan_update(inspect(path, remote_details=True))


def verify_remote_default(path: Path, plan: Plan) -> None:
    try:
        out = run_git(
            path,
            "ls-remote",
            "--symref",
            "--end-of-options",
            plan.remote,
            "HEAD",
            timeout=NETWORK_TIMEOUT,
        ).stdout
    except GitFailure as exc:
        raise Fail(f"could not verify the remote default branch: {exc}") from None
    match = _SYMREF.search(out)
    if match is None:
        raise Skip(
            f"remote '{plan.remote}' did not report its default branch; "
            "cannot verify it"
        )
    actual = match.group(1)
    if actual != plan.default:
        raise Skip(
            f"remote default branch is '{actual}' but the cached "
            f"{plan.remote}/HEAD is '{plan.default}' "
            f"(check, then run: git remote set-head {plan.remote} --auto)"
        )


def fetch_upstream(path: Path, plan: Plan) -> None:
    refspec = f"+refs/heads/{plan.default}:{plan.tracking_ref}"
    try:
        run_git(
            path,
            "fetch",
            "--quiet",
            "--no-tags",
            "--no-prune",
            "--no-recurse-submodules",
            "--no-write-fetch-head",
            "--refmap=",
            "--end-of-options",
            plan.remote,
            refspec,
            timeout=NETWORK_TIMEOUT,
        )
    except GitFailure as exc:
        raise Fail(f"fetch failed: {exc}") from None


def revalidate(path: Path, plan: Plan) -> None:
    try:
        current = evaluate(path)
    except Skip as exc:
        raise Fail(f"repository changed during update ({exc}); not modified") from None
    except GitFailure as exc:
        raise Fail(f"repository changed during update ({exc}); not modified") from None
    if current != plan:
        raise Fail("repository changed during update; not modified")


def _rev(path: Path, rev: str) -> str:
    return run_git(
        path, "rev-parse", "--verify", "--end-of-options", rev
    ).stdout.strip()


def fast_forward(path: Path, target: str) -> None:
    try:
        run_git(
            path,
            "-c",
            "submodule.recurse=false",
            "merge",
            "--ff-only",
            "--no-overwrite-ignore",
            "--no-autostash",
            "--quiet",
            "--end-of-options",
            target,
        )
    except GitFailure as exc:
        raise Fail(f"fast-forward failed: {exc}") from None


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def update(path: Path, plan: Plan) -> tuple[str, str]:
    verify_remote_default(path, plan)
    fetch_upstream(path, plan)
    revalidate(path, plan)
    old = plan.oid
    new = _rev(path, f"{plan.tracking_ref}^{{commit}}")
    if new == old:
        return UNCHANGED, "up to date"
    counts = run_git(
        path, "rev-list", "--left-right", "--count", f"{old}...{new}"
    ).stdout.split()
    ahead, behind = int(counts[0]), int(counts[1])
    if behind == 0:
        return UNCHANGED, f"ahead {ahead} (not pushed)"
    if ahead:
        raise Fail(
            f"diverged from {plan.remote}/{plan.default}: "
            f"ahead {ahead}, behind {behind}"
        )
    fast_forward(path, new)
    head = _rev(path, "HEAD")
    if head != new:
        raise Fail(f"HEAD is {head} after fast-forward, expected {new}")
    return UPDATED, f"{old}..{new} ({_plural(behind, 'commit')})"


@dataclass
class Report:
    counts: dict[str, int] = field(default_factory=dict)
    not_processed: int = 0
    interrupted: bool = False

    def add(self, label: str) -> None:
        self.counts[label] = self.counts.get(label, 0) + 1

    @property
    def failed(self) -> int:
        return self.counts.get(FAILED, 0)


def run(
    repositories: list[Repository],
    *,
    dry_run: bool,
    emit: Callable[[str], None],
) -> Report:
    report = Report()
    width = max((len(r.rel) for r in repositories), default=0)

    def line(label: str, repo: Repository, reason: str = "") -> None:
        report.add(label)
        emit(f"{label:<11} {repo.rel:<{width}}  {reason}".rstrip())

    for index, repo in enumerate(repositories):
        try:
            plan = evaluate(repo.path)
            if dry_run:
                line(ELIGIBLE, repo, "would fetch, then fast-forward if possible")
            else:
                line(*_labelled(update(repo.path, plan), repo))
        except Skip as exc:
            line(SKIPPED, repo, str(exc))
        except Fail as exc:
            line(FAILED, repo, redact(str(exc)))
        except GitFailure as exc:
            line(FAILED, repo, redact(str(exc)))
        except KeyboardInterrupt:
            line(INTERRUPTED, repo, "interrupted; check it with git status")
            report.interrupted = True
            report.not_processed = len(repositories) - index - 1
            break
    return report


def _labelled(result: tuple[str, str], repo: Repository) -> tuple[str, Repository, str]:
    label, reason = result
    return label, repo, reason


def summary(report: Report, *, dry_run: bool) -> str:
    c = report.counts.get
    if dry_run:
        text = (
            f"Dry run: {c(ELIGIBLE, 0)} eligible, {c(SKIPPED, 0)} skipped, "
            f"{c(FAILED, 0)} failed. Nothing was fetched or changed; eligible "
            "repositories are updated only if a fast-forward turns out to be "
            "possible."
        )
    else:
        text = (
            f"Summary: {c(UPDATED, 0)} updated, {c(UNCHANGED, 0)} unchanged, "
            f"{c(SKIPPED, 0)} skipped, {c(FAILED, 0)} failed"
        )
    if report.interrupted:
        text += f"; interrupted, {report.not_processed} not processed"
    return text
