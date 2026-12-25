"""``repo settings audit | plan | apply``: options, output and exit statuses."""

from __future__ import annotations

import functools
import json
import sys
from collections.abc import Callable
from typing import NoReturn

import click

from ..errors import OperationFailed, UsageProblem
from . import config as config_mod
from . import service
from .github import GitHubError, redact
from .service import FAILED_STATUSES, Outcome

HELP = """Audit, plan and apply GitHub repository settings.

Works on remote repositories through an authenticated GitHub CLI (`gh auth login`);
no local clone is needed. The packaged default.toml manages repository settings,
branch protection and security. Pass --baseline-only for merged-branch cleanup
alone, or --config FILE for an independent policy. See docs/repo-settings.md.

Exit status: 0 success, 1 a repository or GitHub operation failed (or apply was
declined), 2 invalid usage or configuration, 3 audit found drift, 130 interrupted.
"""


def _err(message: str) -> None:
    click.echo(f"repo: {redact(message)}", err=True)


def _interactive() -> bool:
    return sys.stdin.isatty()


def guarded[**P](func: Callable[P, int]) -> Callable[P, NoReturn]:
    """Map expected failures to exit statuses without tracebacks."""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> NoReturn:
        try:
            code = func(*args, **kwargs)
        except UsageProblem as exc:
            _err(str(exc))
            sys.exit(2)
        except (OperationFailed, GitHubError) as exc:
            _err(str(exc))
            sys.exit(1)
        except KeyboardInterrupt, click.Abort:
            _err("interrupted")
            sys.exit(130)
        sys.exit(code)

    return wrapper


def target_options[F: Callable[..., object]](func: F) -> F:
    options = [
        click.argument("repos", nargs=-1, metavar="[OWNER/REPO]..."),
        click.option(
            "--owner",
            metavar="OWNER",
            help="Owner for bare names, or whose repositories --all selects.",
        ),
        click.option(
            "--all",
            "all_repos",
            is_flag=True,
            help="Select the owner's non-archived repositories (default owner: you).",
        ),
        click.option(
            "--exclude",
            multiple=True,
            metavar="NAME",
            help="With --all: skip this repository (repeatable).",
        ),
        click.option(
            "--include-forks", is_flag=True, help="With --all: include forks."
        ),
        click.option(
            "--config",
            "config_path",
            metavar="FILE",
            help="Use this TOML instead of packaged default.toml.",
        ),
        click.option(
            "--baseline-only",
            is_flag=True,
            help="Only delete branches after merge.",
        ),
        click.option(
            "--json", "as_json", is_flag=True, help="Print one JSON document on stdout."
        ),
    ]
    for option in reversed(options):
        func = option(func)
    return func


@click.group(
    name="settings", help=HELP, context_settings={"help_option_names": ["-h", "--help"]}
)
def settings() -> None:
    pass


# ------------------------------------------------------------------ output


def _summary(outcomes: list[Outcome], resolved: service.Resolved) -> dict[str, int]:
    count = lambda *s: sum(o.status in s for o in outcomes)  # noqa: E731
    return {
        "selected": len(outcomes),
        "compliant": count("compliant"),
        "changes_required": count("changes"),
        "incomplete": count("incomplete"),
        "applied": count("applied"),
        "skipped": count("skipped") + len(resolved.not_selected),
        "unverified": count("unverified"),
        "failed": sum(
            o.status in FAILED_STATUSES and o.status != "unverified" for o in outcomes
        ),
    }


def _document(command: str, outcomes: list[Outcome], resolved: service.Resolved) -> str:
    doc = {
        "version": 1,
        "command": command,
        "repositories": [
            {
                "name": o.name,
                "status": o.status,
                "appliable": o.appliable,
                "changes": [
                    {"setting": c.setting, "from": c.old, "to": c.new}
                    for c in o.changes
                ],
                "skipped": o.skipped,
                "unreadable": o.unreadable,
                "errors": o.errors,
                **({"security": o.security.states} if o.security else {}),
                **(
                    {
                        "protection": {
                            "name": o.protection.name,
                            "status": o.protection.status,
                            "changes": o.protection.changes,
                            "notes": o.protection.notes,
                            "weakens": o.protection.weakens,
                            "create_body": o.protection.body or None,
                        }
                    }
                    if o.protection
                    else {}
                ),
            }
            for o in outcomes
        ],
        "not_selected": [{"name": n, "reason": r} for n, r in resolved.not_selected],
        "summary": _summary(outcomes, resolved),
    }
    return json.dumps(doc, indent=2, sort_keys=True)


def _render(
    outcomes: list[Outcome], resolved: service.Resolved, *, err: bool = False
) -> None:
    def echo(text: str = "") -> None:
        click.echo(text, err=err)

    for o in outcomes:
        echo(click.style(o.name, bold=True))
        done = o.status in ("applied", "unverified")
        mark = click.style(
            "ok" if o.status == "applied" else "~",
            fg="green" if o.status == "applied" else "yellow",
        )
        if o.status == "compliant":
            echo("  Already compliant")
        elif o.status == "incomplete":
            echo("  Compliance could not be verified")
        for c in o.changes:
            echo(
                f"  {mark} {c.setting:<24} {str(c.old).lower()} -> {str(c.new).lower()}"
            )
        if o.security:
            for key, state in o.security.states.items():
                echo(f"  Security {key}: {state}")
        if o.protection:
            plan = o.protection
            echo(f"  Protection {plan.name}: {plan.status}")
            if plan.body:
                echo(
                    "    ~DEFAULT_BRANCH, "
                    f"enforcement={plan.body['enforcement']}, no bypass actors"
                )
            for line in plan.changes:
                echo(f"    {line}")
            for line in plan.weakens:
                echo(f"    ! weakens: {line}")
            for line in plan.notes:
                echo(f"    {line}")
        if (
            (o.changes or (o.protection and o.protection.status == "create"))
            and o.status != "blocked"
            and not done
            and o.appliable != "yes"
        ):
            reason = (
                "permission is missing"
                if o.appliable == "no"
                else "permission could not be confirmed"
            )
            echo(click.style(f"  ! cannot apply: administrative {reason}", fg="red"))
        for text in o.skipped:
            echo(f"  - {text}")
        for key in o.unreadable:
            echo(f"  - {key}: not reported by GitHub (not inspected, not changed)")
        for text in o.errors:
            echo(click.style(f"  ! {text}", fg="red"))
    if resolved.not_selected:
        echo()
        echo(click.style("Not selected", bold=True))
        for name, reason in resolved.not_selected:
            echo(f"  {name}  {reason}")
    totals = _summary(outcomes, resolved)
    echo()
    echo(click.style("Summary", bold=True))
    rows = [
        ("Repositories selected", "selected"),
        ("Compliant", "compliant"),
        ("Changes required", "changes_required"),
        ("Incomplete inspection", "incomplete"),
    ]
    if any(o.status in ("applied", "unverified") or o.errors for o in outcomes):
        rows.append(("Applied", "applied"))
        rows.append(("Write not verified", "unverified"))
    rows += [("Skipped", "skipped"), ("Failed", "failed")]
    for label, key in rows:
        echo(f"  {label:<24}{totals[key]}")


# ---------------------------------------------------------------- commands


def _run(
    command: str,
    repos: tuple[str, ...],
    *,
    owner: str | None,
    all_repos: bool,
    exclude: tuple[str, ...],
    include_forks: bool,
    config_path: str | None,
    baseline_only: bool,
    as_json: bool,
    yes: bool = False,
) -> int:
    # Local validation first: no GitHub request until everything is valid.
    selection = service.parse_selection(
        repos,
        owner=owner,
        all_repos=all_repos,
        exclude=exclude,
        include_forks=include_forks,
    )
    if baseline_only and config_path is not None:
        raise UsageProblem("--baseline-only and --config are mutually exclusive.")
    config = (
        config_mod.Config(True, {}, {})
        if baseline_only
        else config_mod.load(config_path)
    )

    if not baseline_only and config_path is None and not as_json:
        click.echo("Using default.toml (repository, protection and security).")
    if baseline_only and not as_json:
        click.echo(
            "Baseline only: delete_branch_on_merge. Branch protection is "
            "not checked without a [protection] policy in --config."
        )
    resolved = service.resolve(selection)
    for warning in resolved.warnings:
        _err(f"warning: {warning}")
    outcomes = service.inspect_all(resolved.names, config, resolved.ids)
    for key in service.unused_overrides(config, outcomes):
        _err(
            f"warning: configuration override for {key} matched no selected repository."
        )

    if command == "apply":
        pending = [
            o
            for o in outcomes
            if o.status == "changes"
            and o.appliable == "yes"
            and not service.halted(outcomes)  # a fatal failure: no prompt, no writes
        ]
        if pending:
            _render(outcomes, resolved, err=as_json)
            if not yes:
                if not _interactive():
                    raise UsageProblem(
                        "apply needs confirmation but there is no terminal; "
                        "pass --yes to proceed."
                    )
                if not click.confirm(
                    f"Apply these changes to {len(pending)} "
                    f"{'repository' if len(pending) == 1 else 'repositories'}?",
                    default=False,
                    err=True,
                ):
                    _err("Aborted: no changes were made.")
                    return 1
        try:
            service.apply_all(outcomes)  # also marks unappliable repositories blocked
        except KeyboardInterrupt:
            changed = [
                o.name for o in outcomes if o.status in ("applied", "unverified")
            ]
            _err("interrupted; already changed: " + (", ".join(changed) or "none"))
            raise
        if pending and not as_json:
            click.echo()
            click.echo(click.style("Result", bold=True))

    if as_json:
        click.echo(_document(command, outcomes, resolved))
    else:
        _render(outcomes, resolved)

    if any(o.status in FAILED_STATUSES for o in outcomes):
        return 1
    if command == "apply":
        unverified = [
            o.name for o in outcomes if o.unreadable and o.status != "skipped"
        ]
        if unverified:
            _err(
                "convergence could not be verified (settings not reported by "
                "GitHub): " + ", ".join(unverified)
            )
            return 1
    if command == "audit" and any(
        o.status in ("changes", "incomplete") for o in outcomes
    ):
        return 3
    return 0


@settings.command("audit")
@target_options
@guarded
def audit(
    repos: tuple[str, ...],
    owner: str | None,
    all_repos: bool,
    exclude: tuple[str, ...],
    include_forks: bool,
    config_path: str | None,
    baseline_only: bool,
    as_json: bool,
) -> int:
    """Compare repositories with the desired settings (read-only; exit 3 on drift)."""
    return _run(
        "audit",
        repos,
        owner=owner,
        all_repos=all_repos,
        exclude=exclude,
        include_forks=include_forks,
        config_path=config_path,
        baseline_only=baseline_only,
        as_json=as_json,
    )


@settings.command("plan")
@target_options
@guarded
def plan(
    repos: tuple[str, ...],
    owner: str | None,
    all_repos: bool,
    exclude: tuple[str, ...],
    include_forks: bool,
    config_path: str | None,
    baseline_only: bool,
    as_json: bool,
) -> int:
    """Show the changes `apply` would make (read-only; exit 0 even with changes)."""
    return _run(
        "plan",
        repos,
        owner=owner,
        all_repos=all_repos,
        exclude=exclude,
        include_forks=include_forks,
        config_path=config_path,
        baseline_only=baseline_only,
        as_json=as_json,
    )


@settings.command("apply")
@target_options
@click.option("--yes", is_flag=True, help="Apply without asking for confirmation.")
@guarded
def apply(
    repos: tuple[str, ...],
    owner: str | None,
    all_repos: bool,
    exclude: tuple[str, ...],
    include_forks: bool,
    config_path: str | None,
    baseline_only: bool,
    as_json: bool,
    yes: bool,
) -> int:
    """Apply the changes after one confirmation, then verify them."""
    return _run(
        "apply",
        repos,
        owner=owner,
        all_repos=all_repos,
        exclude=exclude,
        include_forks=include_forks,
        config_path=config_path,
        baseline_only=baseline_only,
        as_json=as_json,
        yes=yes,
    )
