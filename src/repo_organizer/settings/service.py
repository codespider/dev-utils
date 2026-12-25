"""Business logic: target selection, comparison, apply and verification.

``compare`` is the one shared, pure comparison used by audit, plan and apply.
All GitHub access goes through :mod:`.github` (``github.request``).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from ..errors import UsageProblem
from . import github, rulesets, security
from .config import SETTINGS, Config
from .github import GitHubError, parse_full_name

FAILED_STATUSES = frozenset(
    {"failed", "blocked", "unverified", "changed-since-plan", "not-attempted"}
)
# Post-write verification reads the repository up to four times: at once, then
# after each delay below (seconds). GitHub may briefly serve the old value after
# a successful PATCH. The PATCH itself is never repeated.
VERIFY_DELAYS = (0.5, 1.0, 2.0)
MERGE_METHODS = ("allow_squash_merge", "allow_merge_commit", "allow_rebase_merge")


# ---------------------------------------------------------------- selection


@dataclass(frozen=True)
class Selection:
    """A validated, request-free description of what to process."""

    explicit: tuple[str, ...] = ()
    discover: bool = False
    owner: str | None = None  # None with ``discover``: the authenticated user
    excludes: tuple[str, ...] = ()  # case-folded bare or OWNER/REPO names
    include_forks: bool = False


@dataclass
class Resolved:
    names: list[str] = field(default_factory=list)
    ids: dict[str, int] = field(default_factory=dict)  # casefolded name -> repo ID
    not_selected: list[tuple[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def parse_selection(
    repos: tuple[str, ...],
    *,
    owner: str | None,
    all_repos: bool,
    exclude: tuple[str, ...],
    include_forks: bool,
) -> Selection:
    """Validate the local arguments; makes no request."""
    if owner is not None and not github.valid_owner(owner):
        raise UsageProblem(
            f"--owner {owner!r} is not a valid GitHub user or organisation name."
        )
    if repos and all_repos:
        raise UsageProblem("Give repositories or --all, not both.")
    if (exclude or include_forks) and not all_repos:
        raise UsageProblem(
            "--exclude and --include-forks only apply together with --all."
        )
    if not repos and not all_repos:
        hint = "--owner needs repositories or --all. " if owner else ""
        raise UsageProblem(
            f"{hint}No repositories selected. Name them as OWNER/REPO, use "
            "--owner OWNER REPO..., or use --all (optionally with --owner)."
        )
    excludes = tuple(_exclude_name(text) for text in exclude)
    if all_repos:
        return Selection(
            discover=True, owner=owner, excludes=excludes, include_forks=include_forks
        )
    seen: dict[str, str] = {}
    for text in repos:
        full = _full_name(text, owner)
        seen.setdefault(full.casefold(), full)
    return Selection(explicit=tuple(seen[key] for key in sorted(seen)))


def _full_name(text: str, owner: str | None) -> str:
    if "/" not in text:
        if owner is None or not github.valid_repo(text):
            raise UsageProblem(
                f"{text!r} is not OWNER/REPO (a bare name needs --owner)."
            )
        return f"{owner}/{text}"
    try:
        given_owner, repo = parse_full_name(text)
    except ValueError:
        raise UsageProblem(f"{text!r} is not a valid OWNER/REPO name.") from None
    if owner is not None and owner.casefold() != given_owner.casefold():
        raise UsageProblem(f"{text!r} conflicts with --owner {owner}.")
    return f"{given_owner}/{repo}"


def _exclude_name(text: str) -> str:
    if "/" in text:
        try:
            parse_full_name(text)
        except ValueError:
            raise UsageProblem(f"--exclude {text!r} is not a valid name.") from None
    elif not github.valid_repo(text):
        raise UsageProblem(f"--exclude {text!r} is not a valid name.")
    return text.casefold()


def resolve(selection: Selection) -> Resolved:
    """Turn a selection into repository names (discovery needs the network)."""
    if not selection.discover:
        return Resolved(names=list(selection.explicit))
    me = github.request("GET", "user")
    login = me.get("login") if isinstance(me, dict) else None
    if not isinstance(login, str) or not github.valid_owner(login):
        raise GitHubError("malformed", "GitHub did not report the authenticated user.")
    owner = selection.owner or login
    resolved = Resolved()
    items = _list_repositories(owner, login, resolved)
    unused = set(selection.excludes)
    kept: dict[str, str] = {}
    for item in items:
        full = item.get("full_name") if isinstance(item, dict) else None
        if not isinstance(full, str) or not isinstance(item.get("archived"), bool):
            raise GitHubError(
                "malformed", "GitHub returned an unexpected repository list."
            )
        try:
            parse_full_name(full)
        except ValueError:
            raise GitHubError(
                "malformed", "GitHub returned an invalid repository name."
            ) from None
        folded = full.casefold()
        repo_part = folded.split("/", 1)[1]
        if not folded.startswith(owner.casefold() + "/"):
            resolved.not_selected.append((full, f"owned by someone other than {owner}"))
        elif folded in selection.excludes or repo_part in selection.excludes:
            unused -= {folded, repo_part}
            resolved.not_selected.append((full, "excluded"))
        elif item["archived"]:
            resolved.not_selected.append((full, "archived"))
        elif item.get("fork") is True and not selection.include_forks:
            resolved.not_selected.append((full, "fork (use --include-forks)"))
        else:
            kept.setdefault(folded, full)
            if isinstance(item.get("id"), int) and not isinstance(item["id"], bool):
                resolved.ids.setdefault(folded, item["id"])
    for name in sorted(unused):
        resolved.warnings.append(f"--exclude {name} matched no repository of {owner}.")
    resolved.names = [kept[key] for key in sorted(kept)]
    resolved.not_selected.sort(key=lambda row: row[0].casefold())
    return resolved


def _list_repositories(owner: str, login: str, resolved: Resolved) -> list[Any]:
    if owner.casefold() == login.casefold():
        path = "user/repos?affiliation=owner&per_page=100"
    else:
        info = github.request("GET", f"users/{owner}")
        kind = info.get("type") if isinstance(info, dict) else None
        if kind == "Organization":
            path = f"orgs/{owner}/repos?type=all&per_page=100"
        elif kind == "User":
            path = f"users/{owner}/repos?per_page=100"
            resolved.warnings.append(
                f"Only public repositories of {owner} are visible through "
                "GitHub's user listing."
            )
        else:
            raise GitHubError(
                "malformed", f"GitHub did not report whether {owner} is a user."
            )
    items = github.request("GET", path, paginate=True)
    return list(items)


# --------------------------------------------------------------- comparison


@dataclass(frozen=True)
class Change:
    setting: str
    old: bool
    new: bool


@dataclass(frozen=True)
class Repo:
    """The parts of ``GET /repos/{owner}/{repo}`` this tool uses."""

    id: int
    full_name: str
    archived: bool
    admin: bool | None  # None: GitHub did not say
    settings: dict[str, bool | None]
    private: bool = False
    analysis: dict[str, Any] = field(default_factory=dict)


@dataclass
class Outcome:
    name: str
    status: str = "compliant"
    appliable: str = "unknown"  # yes | no | unknown
    changes: list[Change] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)  # managed, not reported
    errors: list[str] = field(default_factory=list)
    desired: dict[str, bool] = field(default_factory=dict)
    repo: Repo | None = None
    security: security.Plan | None = None
    protection: rulesets.Plan | None = None
    fatal: bool = False  # a global failure (auth, rate limit) stopped the run here


def compare(
    current: dict[str, bool | None], desired: dict[str, bool]
) -> tuple[list[Change], list[str]]:
    """Pure: the changes needed and the managed settings GitHub did not report."""
    changes: list[Change] = []
    unreadable: list[str] = []
    for key in SETTINGS:
        if key not in desired:
            continue
        now = current.get(key)
        if now is None:
            unreadable.append(key)
        elif now != desired[key]:
            changes.append(Change(key, now, desired[key]))
    return changes, unreadable


def merge_method_error(
    current: dict[str, bool | None], changes: list[Change]
) -> str | None:
    """At least one merge method must stay enabled in the resulting state."""
    result = dict(current)
    result.update({c.setting: c.new for c in changes})
    if all(result.get(key) is False for key in MERGE_METHODS):
        return "at least one merge method (squash, merge or rebase) must remain enabled"
    return None


def parse_repo(body: Any) -> Repo:
    if not isinstance(body, dict):
        raise GitHubError(
            "malformed", "GitHub returned an unexpected repository response."
        )
    rid, full = body.get("id"), body.get("full_name")
    if isinstance(rid, bool) or not isinstance(rid, int) or not isinstance(full, str):
        raise GitHubError(
            "malformed", "GitHub returned an unexpected repository response."
        )
    perms = body.get("permissions")
    admin = perms.get("admin") if isinstance(perms, dict) else None
    settings = {
        k: (body[k] if isinstance(body.get(k), bool) else None) for k in SETTINGS
    }
    return Repo(
        rid,
        full,
        body.get("archived") is True,
        admin if isinstance(admin, bool) else None,
        settings,
        body.get("private") is True,
        body["security_and_analysis"]
        if isinstance(body.get("security_and_analysis"), dict)
        else {},
    )


def read_repo(name: str) -> Repo:
    return parse_repo(github.request("GET", f"repos/{name}"))


def identity_problem(name: str, repo: Repo, expected_id: int | None) -> str | None:
    """Why GitHub's answer is not the repository that was selected, if it is not.

    Only a change of letter case is accepted. Anything else (rename, transfer,
    redirect, replacement) must be reselected deliberately by the user.
    """
    if repo.full_name.casefold() != name.casefold():
        return (
            f"GitHub resolved {name} to {repo.full_name} (renamed, transferred "
            f"or redirected); not processed. Select {repo.full_name} explicitly "
            "if that is intended."
        )
    if expected_id is not None and repo.id != expected_id:
        return (
            f"repository ID changed since discovery ({expected_id} -> {repo.id}); "
            "the repository was replaced; not processed"
        )
    return None


def inspect(name: str, config: Config, expected_id: int | None = None) -> Outcome:
    """Read one repository and compute its outcome (never writes)."""
    repo = read_repo(name)
    problem = identity_problem(name, repo, expected_id)
    if problem:
        return Outcome(name, "failed", errors=[problem])
    desired = config.desired(repo.full_name)
    outcome = Outcome(repo.full_name, desired=desired, repo=repo)
    outcome.appliable = {True: "yes", False: "no", None: "unknown"}[repo.admin]
    if repo.archived:
        outcome.status = "skipped"
        outcome.skipped.append("archived repositories cannot be modified")
        return outcome
    outcome.changes, outcome.unreadable = compare(repo.settings, desired)
    problem = (
        merge_method_error(repo.settings, outcome.changes) if outcome.changes else None
    )
    if problem:
        outcome.status = "failed"
        outcome.errors.append(problem)
        outcome.changes = []
    elif outcome.changes:
        outcome.status = "changes"
    elif outcome.unreadable:
        outcome.status = "incomplete"  # nothing differs, but not everything was seen
    policy = config.policy(repo.full_name)
    if policy and not problem:
        result = repo.settings | {c.setting: c.new for c in outcome.changes}
        plan = rulesets.inspect(repo.full_name, policy, result)
        outcome.protection = plan
        if plan.status == "blocked":
            outcome.status = "blocked"
            outcome.appliable = "no"
            outcome.errors.append("Protection blocked. No changes made.")
        elif plan.status == "create":
            outcome.status = "changes"
        elif plan.status == "unsupported" and outcome.status == "compliant":
            outcome.status = "skipped"
    safeguards = config.safeguards(repo.full_name)
    if safeguards and outcome.status not in FAILED_STATUSES:
        sec = security.inspect(
            repo.full_name, safeguards, repo.private, repo.analysis, repo.admin is True
        )
        outcome.security = sec
        if sec.unsupported and safeguards.get("mode") == "required":
            outcome.status = "blocked"
            outcome.errors.append("Required security features unavailable.")
            outcome.appliable = "no"
        elif sec.pending:
            outcome.status = "changes"
        elif sec.unsupported and outcome.status == "compliant":
            outcome.status = "skipped"
    return outcome


def inspect_all(
    names: list[str], config: Config, ids: dict[str, int] | None = None
) -> list[Outcome]:
    """Inspect every target; a failure stops only that repository (or all, if fatal)."""
    outcomes: list[Outcome] = []
    seen: dict[int, str] = {}
    stopped = False
    for name in names:
        if stopped:
            outcomes.append(
                Outcome(
                    name,
                    "not-attempted",
                    errors=["not attempted: an earlier request stopped the run"],
                )
            )
            continue
        try:
            outcome = inspect(name, config, (ids or {}).get(name.casefold()))
        except GitHubError as exc:
            outcomes.append(Outcome(name, "failed", errors=[str(exc)], fatal=exc.fatal))
            stopped = exc.fatal
            continue
        repo = outcome.repo
        if repo is not None and repo.id in seen:
            outcome = Outcome(
                name, "skipped", skipped=[f"same repository as {seen[repo.id]}"]
            )
        elif repo is not None:
            seen[repo.id] = outcome.name
        outcomes.append(outcome)
    return outcomes


def halted(outcomes: list[Outcome]) -> bool:
    """True once any request hit a global failure; nothing may be written then."""
    return any(o.fatal for o in outcomes)


def unused_overrides(config: Config, outcomes: list[Outcome]) -> list[str]:
    names = {o.name.casefold() for o in outcomes}
    return sorted(key for key in config.overrides if key not in names)


# -------------------------------------------------------------------- apply


def drift(
    planned: Repo, fresh: Repo, desired: dict[str, bool]
) -> tuple[str, str] | None:
    """Compare a fresh read with the state the plan used: (status, reason)."""
    if fresh.id != planned.id:
        return (
            "changed-since-plan",
            f"repository identity changed (ID {planned.id} -> {fresh.id})",
        )
    if fresh.full_name.casefold() != planned.full_name.casefold():
        return (
            "changed-since-plan",
            "repository was renamed or transferred "
            f"({planned.full_name} -> {fresh.full_name})",
        )
    if fresh.archived:
        return "changed-since-plan", "repository is now archived"
    if fresh.admin is not True:
        return "blocked", "administrative permission is no longer confirmed"
    moved = [
        k
        for k in SETTINGS
        if k in desired and fresh.settings.get(k) != planned.settings.get(k)
    ]
    if moved:
        return "changed-since-plan", "settings changed since the plan: " + ", ".join(
            moved
        )
    return None


def apply_all(outcomes: list[Outcome]) -> None:
    """Write every outcome with status ``changes``; sequential, no rollback."""
    stopped = halted(outcomes)  # a fatal failure while inspecting also stops writes
    for outcome in outcomes:
        if outcome.status != "changes":
            continue
        if stopped:
            outcome.status = "not-attempted"
            outcome.errors.append("not attempted: an earlier request stopped the run")
            continue
        try:
            _apply_one(outcome)
        except GitHubError as exc:
            if outcome.status == "changes":
                outcome.status = "failed"
            outcome.errors.append(str(exc))
            outcome.fatal = exc.fatal
            stopped = exc.fatal


def _apply_one(outcome: Outcome) -> None:
    planned = outcome.repo
    assert planned is not None
    if outcome.appliable != "yes":
        outcome.status = "blocked"
        why = "is missing" if outcome.appliable == "no" else "could not be confirmed"
        outcome.errors.append(f"cannot apply: administrative permission {why}")
        return
    fresh = read_repo(outcome.name)
    found = drift(planned, fresh, outcome.desired)
    if found:
        outcome.status, reason = found
        outcome.errors.append(reason)
        return
    sec = outcome.security
    if sec and sec.pending:
        checked = security.inspect(
            outcome.name, sec.policy, fresh.private, fresh.analysis, True
        )
        if fresh.private != planned.private or checked.states != sec.states:
            outcome.status = "changed-since-plan"
            outcome.errors.append(
                "Security settings or visibility changed since planning."
            )
            return
    plan = outcome.protection
    if plan and plan.status == "create":
        try:
            rulesets.create(outcome.name, plan)
        except GitHubError:
            if plan.status == "unverified":
                outcome.status = "unverified"
            raise
        if plan.status == "blocked":
            outcome.status = "blocked"
            outcome.errors.append("Protection blocked. No changes made.")
            return
        if not outcome.changes and not (sec and sec.pending):
            outcome.status = (
                "applied"
                if plan.status == "created"
                else ("incomplete" if outcome.unreadable else "skipped")
            )
            return
        if plan.status == "created":
            found = drift(planned, read_repo(outcome.name), outcome.desired)
            if found:
                outcome.status, reason = found
                outcome.errors.append(reason)
                return
    if sec and sec.pending:
        _apply_security(outcome, planned, sec)
        if outcome.status != "changes":
            return
        if not outcome.changes:
            outcome.status = "applied"
            return
    reply = github.request(
        "PATCH",
        f"repos/{outcome.name}",
        body={c.setting: c.new for c in outcome.changes},
    )
    outcome.status = "unverified"  # until a re-read confirms it
    _verify(outcome, planned.id, reply)


def _apply_security(outcome: Outcome, planned: Repo, sec: security.Plan) -> None:
    for key in sec.pending:
        current = read_repo(outcome.name)
        problem = drift(planned, current, outcome.desired)
        if problem or current.private != planned.private:
            outcome.status = "changed-since-plan"
            outcome.errors.append(problem[1] if problem else "Visibility changed.")
            return
        security.enable(outcome.name, key)
        outcome.status = "unverified"
        sec.states[key] = "verification pending"
        for delay in (0.0, *VERIFY_DELAYS):
            if delay:
                _sleep(delay)
            fresh = read_repo(outcome.name)
            problem = drift(planned, fresh, outcome.desired)
            if problem or fresh.private != planned.private:
                outcome.errors.append(problem[1] if problem else "Visibility changed.")
                return
            if (
                security.read_state(
                    outcome.name, key, fresh.private, fresh.analysis, True
                )
                == "enabled"
            ):
                sec.states[key] = "enabled"
                outcome.status = "changes"
                break
        else:
            outcome.errors.append(f"GitHub has not confirmed {key}. Audit again later.")
            return


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _verify(outcome: Outcome, repo_id: int, reply: Any) -> None:
    """Re-read until every written value shows, within the bounded schedule.

    Only an expected value that is absent or not yet visible is retried; an
    identity change or any GitHub failure ends verification at once.
    """
    problems: list[str] = []
    attempts = 0
    for delay in (0.0, *VERIFY_DELAYS):
        if delay:
            _sleep(delay)
        attempts += 1
        try:
            after = read_repo(outcome.name)
        except GitHubError as exc:
            raise GitHubError(
                exc.kind, f"verification read failed after the write: {exc}", exc.status
            ) from exc
        moved = identity_problem(outcome.name, after, repo_id)
        if moved:
            outcome.errors.append("after the write: " + moved)
            return
        problems = []
        for c in outcome.changes:
            seen = after.settings.get(c.setting)
            want = str(c.new).lower()
            if seen is None:
                problems.append(
                    f"{c.setting}: absent from GitHub's response (expected {want})"
                )
            elif seen is not c.new:
                problems.append(
                    f"{c.setting}: expected {want}, last observed {str(seen).lower()}"
                )
        if not problems:
            outcome.status = "applied"
            return
    hint = ""
    if isinstance(reply, dict):
        said = [
            f"{c.setting}={str(reply[c.setting]).lower()}"
            for c in outcome.changes
            if isinstance(reply.get(c.setting), bool)
        ]
        if said:
            hint = "; the PATCH response reported " + ", ".join(said)
    outcome.errors.append(
        f"not confirmed after {attempts} reads: " + "; ".join(problems) + hint
    )
