"""Command-line interface for ``git-branch-cleanup``."""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import click

from git_common.git import GitFailure, check_version, redact

from . import core

HELP = """Find and safely delete obsolete local Git branches.

By default this is a read-only preview: nothing is fetched, pruned, deleted
or reconfigured. Nothing changes unless --refresh or --apply is given.

A branch is deleted only when ALL of these hold: it tracks a branch on the
selected remote; that remote branch is confirmed gone after a refresh in the
same run; its tip is merged into the base and into the current HEAD; and it
is not protected (current branch, branches checked out in any worktree, the
default branch, the base branch, main, master, develop, development, and any
--protect pattern or 'branch-cleanup.protect' Git config value).

Deletion uses 'git branch -d' only, after explicit interactive confirmation.

\b
Exit status: 0 success, preview, nothing to do, or confirmation declined;
             1 operational failure, refused refresh, non-interactive --apply,
               or any skipped/failed deletion;
             2 usage error.
"""


def _stdin_is_interactive() -> bool:
    return sys.stdin.isatty()


def _confirm(prompt: str) -> bool:
    return click.confirm(prompt, default=False)


def _home_relative(path: Path) -> str:
    for home in (Path.home(), Path.home().resolve()):
        if path.is_relative_to(home):
            return "~/" + str(path.relative_to(home))
    return str(path)


def _rows(decisions: list[core.Decision], width: int) -> list[str]:
    return [f"  {d.branch.name.ljust(width)}  {d.text}" for d in decisions]


def render(state: core.RepoState, decisions: list[core.Decision]) -> str:
    lines: list[str] = []
    lines.append(f"Repository: {_home_relative(state.repo.toplevel)}")
    if state.head_ref is None:
        current = "(detached HEAD)"
    else:
        current = state.head_ref.removeprefix(core.HEADS)
        if state.head_oid is None:
            current += " (no commits yet)"
    lines.append(f"Current branch: {current}")
    lines.append(f"Remote: {state.remote or '(none)'}")
    if state.base is not None:
        lines.append(f"Base: {state.base.display} ({state.base.note})")
    else:
        lines.append(f"Base: undetermined ({state.base_problem})")
    if state.refreshed:
        lines.append(f"Remote refresh: '{state.remote}' was refreshed in this run")
    else:
        lines.append(
            "Remote refresh: not performed; upstream status is based on local "
            "remote-tracking refs and is unverified"
        )

    candidates = [d for d in decisions if d.candidate]
    potential = [d for d in decisions if d.potential]
    skipped = [d for d in decisions if not d.candidate and not d.potential]
    width = max([20, *(len(d.branch.name) for d in decisions)])

    if candidates:
        lines += ["", "Candidates", *_rows(candidates, width)]
    if potential:
        lines += [
            "",
            "Potential candidates (not verified against remote; use --refresh)",
            *_rows(potential, width),
        ]
    if skipped:
        lines += ["", "Skipped", *_rows(skipped, width)]
    if state.blockers:
        lines += ["", "Deletion disabled:", *(f"  {b}" for b in state.blockers)]

    summary = f"Summary: {len(candidates)} candidates"
    if potential:
        summary += f", {len(potential)} potential candidates"
    summary += f", {len(skipped)} skipped"
    lines += ["", summary]
    return "\n".join(lines)


@dataclass
class Outcome:
    deleted: list[tuple[str, str]] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)

    def render(self) -> str:
        lines = []
        for title, items in (
            ("Deleted", self.deleted),
            ("Skipped", self.skipped),
            ("Failed", self.failed),
        ):
            if items:
                width = max(20, *(len(n) for n, _ in items))
                lines += [
                    "",
                    title,
                    *(f"  {n.ljust(width)}  {why}" for n, why in items),
                ]
        lines += [
            "",
            f"Summary: {len(self.deleted)} deleted, {len(self.skipped)} skipped, "
            f"{len(self.failed)} failed",
        ]
        return "\n".join(lines)


def _collect(
    repo: core.Repo,
    remotes: tuple[str, ...],
    remote: str | None,
    base: str | None,
    protect: tuple[str, ...],
    refreshed: bool,
    remote_head: core.RemoteHead | None,
) -> core.RepoState:
    return core.collect_state(
        repo,
        remotes=remotes,
        remote=remote,
        base_arg=base,
        protect=protect,
        refreshed=refreshed,
        remote_head=remote_head,
    )


def _delete(
    confirmed: core.RepoState,
    names: list[str],
    collect: Callable[[], core.RepoState],
    outcome: Outcome,
) -> None:
    for name in names:
        oid = confirmed.branch(name).oid  # type: ignore[union-attr]
        try:
            problem = core.revalidate(confirmed, collect(), name)
        except (GitFailure, core.CleanupError) as exc:
            problem = f"Revalidation failed: {exc}"
        if problem:
            outcome.skipped.append((name, problem))
            continue
        result = core.delete_branch(confirmed.repo, name)
        if result.returncode == 0:
            outcome.deleted.append((name, f"was {oid[:12]}"))
        else:
            message = redact(result.stderr.strip()) or f"exit {result.returncode}"
            outcome.failed.append((name, f"Git refused: {message}"))


def run(
    cwd: Path,
    *,
    refresh: bool,
    apply: bool,
    remote_opt: str | None,
    base_opt: str | None,
    protect: tuple[str, ...],
) -> int:
    check_version(cwd)
    repo = core.discover(cwd)
    remotes = core.list_remotes(repo)
    remote = core.select_remote(remotes, remote_opt)
    if base_opt is not None:
        core.validate_base(repo, base_opt)
    refresh = refresh or apply

    remote_head: core.RemoteHead | None = None
    if refresh:
        if remote is None:
            click.echo("Error: no remote is configured; nothing to refresh.", err=True)
            return 1
        core.check_refresh_allowed(repo, remote)
        try:
            core.fetch_remote(repo, remote)
            remote_head = core.query_remote_head(repo, remote)
        except GitFailure as exc:
            click.echo(f"Error: remote refresh failed: {exc}", err=True)
            click.echo("No branches were deleted.", err=True)
            return 1

    def collect() -> core.RepoState:
        return _collect(repo, remotes, remote, base_opt, protect, refresh, remote_head)

    state = collect()
    decisions = core.classify(state)
    click.echo(render(state, decisions))
    if not apply:
        return 0

    candidates = [d for d in decisions if d.candidate]
    if state.blockers:
        click.echo("\nNo branches were deleted because deletion is disabled.")
        return 1
    if not candidates:
        click.echo("\nNothing to delete.")
        return 0

    click.echo("\nBranches to delete:")
    width = max(len(d.branch.name) for d in candidates)
    for d in candidates:
        click.echo(f"  {d.branch.name.ljust(width)}  {d.branch.oid[:12]}")
    if not _stdin_is_interactive():
        click.echo(
            "\nInteractive confirmation is required, but standard input is not a "
            "terminal. No branches were deleted.",
            err=True,
        )
        return 1
    if not _confirm(f"Delete {len(candidates)} branch(es)?"):
        click.echo("No branches deleted.")
        return 0

    names = [d.branch.name for d in candidates]
    outcome = Outcome()
    try:
        _delete(state, names, collect, outcome)
    except KeyboardInterrupt:
        done = len(outcome.deleted) + len(outcome.skipped) + len(outcome.failed)
        click.echo("\nInterrupted; remaining branches were not processed:")
        click.echo("".join(f"\n  {n}" for n in names[done:]).lstrip("\n"))
        click.echo(outcome.render())
        return 130
    click.echo(outcome.render())
    return 1 if outcome.skipped or outcome.failed else 0


@click.command(help=HELP, context_settings={"help_option_names": ["-h", "--help"]})
@click.option(
    "--dry-run",
    is_flag=True,
    help="Preview only (the default). Cannot be combined with --apply.",
)
@click.option(
    "--refresh",
    is_flag=True,
    help="Fetch and prune the selected remote's tracking refs (no tags), verify its "
    "default branch, then preview. Never deletes local branches.",
)
@click.option(
    "--apply",
    "apply_",
    is_flag=True,
    help="Refresh, show the exact deletion list, ask for confirmation (default No), "
    "then delete with 'git branch -d'.",
)
@click.option(
    "--remote",
    metavar="NAME",
    help="Remote whose tracking branches are considered. Required when the "
    "repository has more than one remote.",
)
@click.option(
    "--base",
    metavar="REF",
    help="Branch or remote-tracking ref that branches must be merged into "
    "(default: the remote's default branch).",
)
@click.option(
    "--protect",
    metavar="PATTERN",
    multiple=True,
    help="Never delete branches matching this pattern (fnmatch syntax, '*' also "
    "matches '/'). Repeatable; adds to built-in and configured protections.",
)
def main(
    dry_run: bool,
    refresh: bool,
    apply_: bool,
    remote: str | None,
    base: str | None,
    protect: tuple[str, ...],
) -> None:
    if dry_run and apply_:
        raise click.UsageError("--dry-run cannot be combined with --apply.")
    try:
        code = run(
            Path.cwd(),
            refresh=refresh,
            apply=apply_,
            remote_opt=remote,
            base_opt=base,
            protect=protect,
        )
    except core.UsageProblem as exc:
        raise click.UsageError(str(exc)) from exc
    except (core.CleanupError, GitFailure) as exc:
        click.echo(f"Error: {exc}", err=True)
        sys.exit(1)
    sys.exit(code)
