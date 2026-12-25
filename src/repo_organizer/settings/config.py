"""Optional TOML configuration for ``repo settings``.

Without a file the built-in baseline applies. With a file only the settings it
names are managed (plus the baseline when ``baseline = true``). Everything is
validated before any GitHub request is made.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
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
_TOP = ("version", "baseline", "repository", "overrides")


@dataclass(frozen=True)
class Config:
    baseline: bool
    repository: dict[str, bool]
    overrides: dict[str, dict[str, bool]]  # keyed by case-folded OWNER/REPO

    def desired(self, full_name: str) -> dict[str, bool]:
        """The values to enforce for one repository (later layers win)."""
        values = dict(BASELINE) if self.baseline else {}
        values.update(self.repository)
        values.update(self.overrides.get(full_name.casefold(), {}))
        return values


def _unknown(path: str) -> UsageProblem:
    if path == "protection" or path.endswith(".protection"):
        return UsageProblem(
            f"Configuration key `{path}` is not supported by this version of "
            "`repo settings`."
        )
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
            if key != "repository":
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
    return Config(baseline, repository, overrides)


def load(path: str | None) -> Config:
    """Load ``--config FILE``; with no file, only the baseline is managed."""
    if path is None:
        return Config(True, {}, {})
    file = Path(path).expanduser()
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
