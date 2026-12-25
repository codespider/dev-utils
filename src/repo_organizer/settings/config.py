"""Optional TOML configuration for ``repo settings``.

Without a file the packaged policy applies. With a file only the settings it
names are managed (plus the baseline when ``baseline = true``). Everything is
validated before any GitHub request is made.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..errors import UsageProblem
from .github import parse_full_name

SETTINGS = (
    "delete_branch_on_merge",
    "allow_squash_merge",
    "allow_merge_commit",
    "allow_rebase_merge",
    "allow_auto_merge",
    "allow_update_branch",
    "has_issues",
    "has_wiki",
    "has_projects",
)
BASELINE: dict[str, bool] = {"delete_branch_on_merge": True}
VERSION = 1
_TOP = ("version", "baseline", "repository", "overrides", "protection", "security")


@dataclass(frozen=True)
class Config:
    baseline: bool
    repository: dict[str, bool]
    overrides: dict[str, dict[str, bool]]  # keyed by case-folded OWNER/REPO

    protection: dict[str, Any] = field(default_factory=dict)
    protection_overrides: dict[str, dict[str, Any]] = field(default_factory=dict)

    security: dict[str, Any] = field(default_factory=dict)
    security_overrides: dict[str, dict[str, Any]] = field(default_factory=dict)

    def safeguards(self, name: str) -> dict[str, Any]:
        policy = self.security | self.security_overrides.get(name.casefold(), {})
        return {} if policy.get("mode") == "unmanaged" else policy

    def policy(self, full_name: str) -> dict[str, Any]:
        values = self.protection | self.protection_overrides.get(
            full_name.casefold(), {}
        )
        return {} if values.get("mode") == "unmanaged" else values

    def desired(self, full_name: str) -> dict[str, bool]:
        """The values to enforce for one repository (later layers win)."""
        values = dict(BASELINE) if self.baseline else {}
        values.update(self.repository)
        values.update(self.overrides.get(full_name.casefold(), {}))
        return values


def _unknown(path: str) -> UsageProblem:
    return UsageProblem(f"Unknown configuration key `{path}`.")


def _table(value: object, path: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise UsageProblem(f"Configuration `{path}` must be a table.")
    return value


def _settings(value: object, path: str) -> dict[str, bool]:
    table = _table(value, path)
    result: dict[str, bool] = {}
    for key, item in table.items():
        if key not in SETTINGS:
            raise _unknown(f"{path}.{key}")
        if not isinstance(item, bool):
            raise UsageProblem(f"Configuration `{path}.{key}` must be true or false.")
        result[key] = item
    return result


def parse(data: dict[str, Any]) -> Config:
    for key in data:
        if key not in _TOP:
            raise _unknown(key)
    if "version" not in data:
        raise UsageProblem(
            f"Configuration is missing `version` (use `version = {VERSION}`)."
        )
    version = data["version"]
    if isinstance(version, bool) or version != VERSION:
        raise UsageProblem(
            f"Unsupported configuration `version` {version!r}; this release supports "
            f"version {VERSION}."
        )
    baseline = data.get("baseline", False)
    if not isinstance(baseline, bool):
        raise UsageProblem("Configuration `baseline` must be true or false.")
    repository = _settings(data.get("repository", {}), "repository")
    overrides: dict[str, dict[str, bool]] = {}
    protection = _protection(data.get("protection", {}), "protection")
    security = _security(data.get("security", {}), "security")
    sec_overrides = {}
    policies = {}
    for name, raw in _table(data.get("overrides", {}), "overrides").items():
        label = f'overrides."{name}"'
        try:
            parse_full_name(name)
        except ValueError:
            raise UsageProblem(
                f"Configuration `{label}` must be named OWNER/REPO."
            ) from None
        table = _table(raw, label)
        for key in table:
            if key not in ("repository", "protection", "security"):
                raise _unknown(f"{label}.{key}")
        folded = name.casefold()
        if folded in overrides:
            raise UsageProblem(
                f"Configuration has two overrides for `{name}` "
                "(names are case-insensitive)."
            )
        overrides[folded] = _settings(
            table.get("repository", {}), f"{label}.repository"
        )
        if "security" in table:
            sec_overrides[folded] = _security(
                table["security"], f"{label}.security", security
            )
        if "protection" in table:
            policies[folded] = _protection(
                table["protection"], f"{label}.protection", protection
            )
    return Config(
        baseline, repository, overrides, protection, policies, security, sec_overrides
    )


def load(path: str | None) -> Config:
    """Load ``--config FILE``; otherwise use the installed policy."""
    file = (
        Path(__file__).with_name("default.toml")
        if path is None
        else Path(path).expanduser()
    )
    try:
        with file.open("rb") as handle:
            data = tomllib.load(handle)
    except OSError as exc:
        raise UsageProblem(
            f"Cannot read configuration {file}: {exc.strerror}."
        ) from exc
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise UsageProblem(f"Invalid TOML in {file}: {exc}") from exc
    return parse(data)


def _nonblank(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value.isprintable()


def _checks(value: Any, path: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise UsageProblem(f"{path} must be an array.")
    checks: dict[str, dict[str, Any]] = {}
    for item in value:
        check = {"context": item} if isinstance(item, str) else _table(item, path)
        if set(check) - {"context", "integration_id"} or not _nonblank(
            check.get("context")
        ):
            raise UsageProblem(f"{path} needs a context and optional integration_id.")
        app = check.get("integration_id", 1)
        if type(app) is not int or app <= 0:
            raise UsageProblem(f"{path}.integration_id must be a positive integer.")
        if check["context"] in checks:
            raise UsageProblem(f"Duplicate context in {path}.")
        checks[check["context"]] = check
    return list(checks.values())


EXTRA_APPROVAL = "require_extra_approval_for_unattributed_changes"
PR_FIELDS = {
    "required_approvals": "required_approving_review_count",
    "require_conversation_resolution": "required_review_thread_resolution",
    EXTRA_APPROVAL: EXTRA_APPROVAL,
    "allowed_merge_methods": "allowed_merge_methods",
}
SIMPLE_RULES = {
    "prevent_deletion": "deletion",
    "prevent_force_push": "non_fast_forward",
    "require_linear_history": "required_linear_history",
}


def _protection(
    value: Any, path: str, base: dict[str, Any] | None = None
) -> dict[str, Any]:
    result = {}
    for key, item in _table(value, path).items():
        label = f"{path}.{key}"
        if key == "mode":
            valid = item in ("auto", "required", "unmanaged")
        elif key == "name":
            valid = _nonblank(item)
        elif key == "enforcement":
            valid = item in ("active", "disabled")
        elif key == "required_approvals":
            valid = type(item) is int and 0 <= item <= 10
        elif key == "required_checks":
            result[key] = _checks(item, label)
            continue
        elif key == "allowed_merge_methods":
            valid = (
                isinstance(item, list)
                and bool(item)
                and all(x in ("squash", "merge", "rebase") for x in item)
                and len(set(item)) == len(item)
            )
        elif (
            key in SIMPLE_RULES
            or key in PR_FIELDS
            or key in ("require_pull_request", "strict_status_checks")
        ):
            valid = isinstance(item, bool)
        else:
            raise _unknown(label)
        if not valid:
            raise UsageProblem(f"Invalid configuration value for {label}.")
        result[key] = item
    merged = (base or {}) | result
    if merged.get("require_pull_request") is False:
        for field_name in PR_FIELDS:
            if field_name in merged:
                raise UsageProblem(
                    f"{path}.require_pull_request=false conflicts with {field_name}."
                )
    return result


SECURITY_KEYS = (
    "secret_scanning",
    "push_protection",
    "dependabot_alerts",
    "dependabot_security_updates",
    "private_vulnerability_reporting",
    "codeql",
)


def _security(
    value: Any, path: str, base: dict[str, Any] | None = None
) -> dict[str, Any]:
    table = _table(value, path)
    for key, item in table.items():
        if key == "mode":
            if item not in ("auto", "required", "unmanaged"):
                raise UsageProblem(f"Invalid {path}.mode")
        elif key not in SECURITY_KEYS:
            raise _unknown(f"{path}.{key}")
        elif not isinstance(item, bool):
            raise UsageProblem(f"{path}.{key} must be boolean")
    merged = (base or {}) | table
    for child, parent in (
        ("push_protection", "secret_scanning"),
        ("dependabot_security_updates", "dependabot_alerts"),
    ):
        if merged.get(child) and merged.get(parent) is False:
            raise UsageProblem(f"{path}.{child} requires {parent}")
    return table
