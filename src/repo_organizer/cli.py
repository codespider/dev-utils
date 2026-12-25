"""Command-line interface for ``repo``."""

from __future__ import annotations

import functools
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import NoReturn

import click

from git_common.git import GitFailure, check_version, redact

from . import clone as clone_mod
from . import pull as pull_mod
from . import status as status_mod
from . import urls
from .config import LAYOUTS, Root, resolve_root, validate_root
from .discovery import Discovery, discover
from .errors import OperationFailed, UsageProblem
from .settings.cli import settings

HELP = """Discover, list, clone, inspect and safely update Git repositories.

Repositories live under a root directory: --root, else $REPO_HOME, else ~/code.
Both flat (<root>/<repo>) and hierarchical (<root>/<host>/<namespace>/<repo>)
checkouts are discovered. Without a subcommand, `repo` behaves like `repo ls`.

Global options must come before the subcommand, e.g. `repo --root ~/src ls`.

Exit status: 0 success, 1 a repository operation failed, 2 invalid usage or
configuration, 130 interrupted.
"""


@dataclass
class Options:
    root: str | None
    layout: str


def _err(message: str) -> None:
    click.echo(f"repo: {message}", err=True)


def _warn(message: str) -> None:
    click.echo(f"repo: warning: {message}", err=True)


def guarded[**P](func: Callable[P, int | None]) -> Callable[P, NoReturn]:
    """Map expected failures to exit statuses without tracebacks."""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> NoReturn:
        try:
            code = func(*args, **kwargs)
        except UsageProblem as exc:
            _err(redact(str(exc)))
            sys.exit(2)
        except (OperationFailed, GitFailure) as exc:
            _err(redact(str(exc)))
            sys.exit(1)
        except KeyboardInterrupt:
            _err("interrupted")
            sys.exit(130)
        sys.exit(code or 0)

    return wrapper


def _root(opts: Options) -> Root:
    return validate_root(resolve_root(opts.root))


def _discover(root: Root, layout: str) -> Discovery:
    found = discover(root.path, layout)
    for warning in found.warnings:
        _warn(warning)
    return found


@click.group(
    name="repo",
    help=HELP,
    invoke_without_command=True,
    context_settings={"help_option_names": ["-h", "--help"]},
)
@click.option(
    "--root",
    metavar="DIR",
    default=None,
    help="Directory containing your repositories (default: $REPO_HOME or ~/code).",
)
@click.option(
    "--layout",
    type=click.Choice(LAYOUTS),
    default="auto",
    show_default=True,
    help="auto: discover both layouts, clone flat. flat: <root>/<repo>. "
    "hierarchical: <root>/<host>/<namespace>/<repo>.",
)
@click.pass_context
def main(ctx: click.Context, root: str | None, layout: str) -> None:
    ctx.obj = Options(root, layout)
    if ctx.invoked_subcommand is None:
        ctx.invoke(ls)


@main.command("ls")
@click.option(
    "--null",
    "-0",
    "null",
    is_flag=True,
    help="Terminate each path with NUL instead of a newline (for xargs -0).",
)
@click.pass_obj
@guarded
def ls(opts: Options, null: bool = False) -> int:
    """List repository paths, one absolute path per line, sorted."""
    root = _root(opts)
    found = _discover(root, opts.layout)
    out = sys.stdout.buffer
    for repo in found.repositories:
        raw = os.fsencode(repo.path)
        if null:
            out.write(raw + b"\0")
        elif b"\n" in raw:
            _warn(f"omitting a path containing a newline (use --null): {repo.path!r}")
        else:
            out.write(raw + b"\n")
    out.flush()
    if not found.repositories:
        _err(f"no repositories found under {root.path}")
    return 0


@main.command("status")
@click.pass_obj
@guarded
def status(opts: Options) -> int:
    """Show branch, working-tree and tracking state (offline, read-only)."""
    root = _root(opts)
    check_version(root.path)
    found = _discover(root, opts.layout)
    rows = status_mod.collect(found.repositories)
    for row in rows:
        if row.error:
            _err(f"{row.repository}: {row.error}")
    status_mod.render(rows, click.echo)
    return 1 if any(r.error for r in rows) else 0


@main.command("clone")
@click.argument("url")
@click.pass_obj
@guarded
def clone(opts: Options, url: str) -> int:
    """Clone URL into the root (flat by default; see --layout).

    Prints only the new repository's absolute path on stdout.
    """
    source = urls.parse(url)
    root = _root(opts)
    parts = clone_mod.destination_parts(source, opts.layout)
    clone_mod.check_destination(root, parts, opts.layout)  # before running Git
    check_version(root.path)
    destination = clone_mod.clone(root, source, opts.layout, notify=_err)
    click.echo(str(destination))
    return 0


@main.command("pull")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Only report which repositories are eligible; no network, no changes.",
)
@click.pass_obj
@guarded
def pull(opts: Options, dry_run: bool) -> int:
    """Fast-forward eligible repositories on their remote's default branch.

    A repository is updated only if it is clean (including untracked files),
    on the remote's default branch tracking it, with no operation in progress,
    and the remote still reports that default branch. Only fast-forwards are
    performed; repository Git hooks run as usual, so use it on trusted
    repositories only. Updated lines show <old>..<new> commit IDs.
    """
    root = _root(opts)
    check_version(root.path)
    found = _discover(root, opts.layout)
    report = pull_mod.run(found.repositories, dry_run=dry_run, emit=click.echo)
    click.echo("")
    click.echo(pull_mod.summary(report, dry_run=dry_run))
    if report.interrupted:
        return 130
    return 1 if report.failed else 0


main.add_command(settings)
