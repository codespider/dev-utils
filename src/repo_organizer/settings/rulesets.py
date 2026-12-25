"""Read and create one default-branch ruleset. Never rewrite existing rules."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import github
from .config import PR_FIELDS, SIMPLE_RULES
from .github import GitHubError

Data = dict[str, Any]
CONDITIONS = {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}
CHECKS = "required_status_checks"
STRICT = "strict_required_status_checks_policy"
PR_DEFAULTS: Data = {
    "required_approving_review_count": 0,
    "required_review_thread_resolution": False,
    "dismiss_stale_reviews_on_push": False,
    "require_code_owner_review": False,
    "require_last_push_approval": False,
    "allowed_merge_methods": ["merge", "squash", "rebase"],
}


@dataclass
class Plan:
    policy: Data
    status: str = "compliant"
    changes: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    weakens: list[str] = field(default_factory=list)
    body: Data = field(default_factory=dict)

    @property
    def name(self) -> str:
        return str(self.policy.get("name", "protect-default-branch"))

    def block(self, reason: str) -> None:
        self.status = "blocked"
        self.notes.append(reason)

    def unsupported(self, exc: GitHubError) -> bool:
        if exc.status != 403 or exc.fatal or "upgrade" not in str(exc).lower():
            return False
        self.status = (
            "blocked" if self.policy.get("mode") == "required" else "unsupported"
        )
        self.notes.append("GitHub requires a plan upgrade for rulesets.")
        return True


def _id(record: Data) -> int:
    value = record.get("id")
    if type(value) is not int or value <= 0:
        raise GitHubError("malformed", "Invalid ruleset ID.")
    return value


def _matches(name: str, plan: Plan) -> list[int]:
    items = github.request(
        "GET",
        f"repos/{name}/rulesets?includes_parents=true&per_page=100",
        paginate=True,
    )
    matches = []
    if not isinstance(items, list):
        raise GitHubError("malformed", "Invalid ruleset list.")
    for item in items:
        if not isinstance(item, dict) or not all(
            isinstance(item.get(k), str) and item[k]
            for k in ("name", "source_type", "target", "source")
        ):
            raise GitHubError("malformed", "Invalid ruleset summary.")
        if item["source_type"] != "Repository":
            plan.notes.append(
                f"Inherited {item['name']} from {item['source']} may overlap."
            )
        elif item["source"].casefold() != name.casefold():
            raise GitHubError("malformed", "Ruleset source differs from repository.")
        elif item["name"] == plan.name:
            if item["target"] != "branch":
                plan.block("Name collision. Choose another protection.name.")
            matches.append(_id(item))
    if len(matches) > 1:
        plan.block("Duplicate ruleset names. Choose another protection.name.")
    return matches


def _read(name: str, ident: int, plan: Plan) -> Data:
    data = github.request("GET", f"repos/{name}/rulesets/{ident}")
    if (
        not isinstance(data, dict)
        or _id(data) != ident
        or data.get("name") != plan.name
        or data.get("target") != "branch"
        or data.get("source_type") != "Repository"
        or str(data.get("source")).casefold() != name.casefold()
    ):
        raise GitHubError("malformed", "Unexpected ruleset identity.")
    if data.get("conditions") != CONDITIONS:
        plan.block("Different branch scope. Choose another protection.name.")
    if not isinstance(data.get("bypass_actors"), list):
        plan.block("Cannot verify bypass_actors.")
    if data.get("enforcement") not in ("active", "disabled"):
        plan.block("Unknown or unsupported enforcement.")
    return data


def _index(data: Data) -> dict[str, Data]:
    rules: dict[str, Data] = {}
    if not isinstance(data.get("rules"), list):
        raise GitHubError("malformed", "Missing rules.")
    for rule in data["rules"]:
        if (
            not isinstance(rule, dict)
            or not isinstance(rule.get("type"), str)
            or not isinstance(rule.get("parameters", {}), dict)
        ):
            raise GitHubError("malformed", "Invalid rule.")
        kind = rule["type"]
        if kind in rules and kind in (*SIMPLE_RULES.values(), "pull_request", CHECKS):
            raise GitHubError("malformed", f"Duplicate rule: {kind}")
        rules[kind] = rule.get("parameters", {})
    return rules


def _checks(plan: Plan, rules: dict[str, Data], new: dict[str, Data]) -> None:
    policy = plan.policy
    params = rules.get(CHECKS, {})
    existing = params.get(CHECKS, [])
    if not isinstance(existing, list) or any(
        not isinstance(c, dict) or not isinstance(c.get("context"), str)
        for c in existing
    ):
        raise GitHubError("malformed", "Unreadable required checks.")
    checks = policy.get("required_checks", [])
    for check in checks:
        if not any(all(c.get(k) == v for k, v in check.items()) for c in existing):
            plan.changes.append(f"require check {check}")
            plan.notes.append(
                f"'{check['context']}' blocks merging until the workflow reports it."
            )
    strict = policy.get("strict_status_checks")
    if strict is not None:
        if not checks and not existing:
            plan.block("strict_status_checks needs required_checks.")
        elif params.get(STRICT) != strict:
            plan.changes.append(f"strict_status_checks -> {strict}")
            if params.get(STRICT) and not strict:
                plan.weakens.append("strict_status_checks")
    if checks:
        new[CHECKS] = {CHECKS: checks, STRICT: bool(strict)}


def _compare(plan: Plan, data: Data | None, settings: Data) -> None:
    policy = plan.policy
    rules = _index(data) if data is not None else {}
    new: dict[str, Data] = {}
    enforcement = policy.get("enforcement", "active")
    if data and "enforcement" in policy and data["enforcement"] != enforcement:
        plan.changes.append(f"enforcement -> {enforcement}")
        if enforcement == "disabled":
            plan.weakens.append("enforcement")
    for key, kind in {**SIMPLE_RULES, "require_pull_request": "pull_request"}.items():
        wanted = policy.get(key)
        if kind == "pull_request" and PR_FIELDS.keys() & policy.keys():
            wanted = True
        if wanted is True:
            new[kind] = {}
        if wanted is not None and wanted != (kind in rules):
            plan.changes.append(f"{key} -> {wanted}")
            if not wanted:
                plan.weakens.append(key)
    pr = rules.get("pull_request", {})
    if "pull_request" in new:
        new["pull_request"] = PR_DEFAULTS.copy()
        for key, param in PR_FIELDS.items():
            if key not in policy:
                continue
            value = policy[key]
            new["pull_request"][param] = value
            old = pr.get(param)
            if key == "allowed_merge_methods" and isinstance(old, list):
                if set(old) == set(value):
                    continue
                weaker = bool(set(value) - set(old))
            else:
                if old == value:
                    continue
                weaker = isinstance(old, int) and isinstance(value, int) and old > value
            plan.changes.append(f"{key}: {old} -> {value}")
            if weaker:
                plan.weakens.append(key)
    _checks(plan, rules, new)
    if policy.get(
        "require_linear_history", "required_linear_history" in rules
    ) and settings.get("allow_merge_commit"):
        plan.notes.append("Linear history prevents merge commits.")
    methods = policy.get("allowed_merge_methods", pr.get("allowed_merge_methods"))
    if methods and all(
        settings.get(f"allow_{m}_merge" if m != "merge" else "allow_merge_commit")
        is False
        for m in methods
    ):
        plan.notes.append("No allowed pull request merge method is enabled.")
    if data is not None:
        if plan.changes:
            plan.block(
                "Existing ruleset differs. Edit it in GitHub (create-only mode)."
            )
        return
    if new and plan.status != "blocked":
        plan.status = "create"
        plan.body = {
            "name": plan.name,
            "target": "branch",
            "conditions": CONDITIONS,
            "bypass_actors": [],
            "enforcement": enforcement,
            "rules": [
                {"type": kind, **({"parameters": params} if params else {})}
                for kind, params in new.items()
            ],
        }
    elif not new and "enforcement" in policy:
        plan.block("Cannot set enforcement without a ruleset or rules.")


def inspect(name: str, policy: Data, settings: Data) -> Plan:
    plan = Plan(policy)
    try:
        matches = _matches(name, plan)
        if plan.status == "blocked":
            return plan
        data = _read(name, matches[0], plan) if matches else None
        if plan.status != "blocked":
            _compare(plan, data, settings)
    except GitHubError as exc:
        if not plan.unsupported(exc):
            raise
    return plan


def create(name: str, plan: Plan) -> None:
    """POST once after rechecking absence. Verify from a separate GET."""
    try:
        check = Plan(plan.policy)
        if _matches(name, check):
            plan.block("Ruleset appeared since planning. Run plan again.")
            return
        reply = github.request("POST", f"repos/{name}/rulesets", body=plan.body)
    except GitHubError as exc:
        if not plan.unsupported(exc):
            raise
        return
    plan.status = "unverified"
    if not isinstance(reply, dict):
        raise GitHubError("malformed", "Invalid ruleset creation response.")
    verify = Plan(plan.policy)
    data = _read(name, _id(reply), verify)
    if verify.status != "blocked":
        _compare(verify, data, {})
    if (
        verify.status == "blocked"
        or data.get("bypass_actors") != []
        or data.get("enforcement") != plan.body["enforcement"]
    ):
        plan.notes.extend(verify.changes + verify.notes)
        raise GitHubError("malformed", "Created ruleset could not be verified.")
    plan.status = "created"
