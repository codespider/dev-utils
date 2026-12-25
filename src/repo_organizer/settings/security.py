"""Read security controls and enable missing features without disabling any."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import github
from .config import SECURITY_KEYS
from .github import GitHubError

SCANNING = {
    "secret_scanning": "secret_scanning",
    "push_protection": "secret_scanning_push_protection",
}
ENDPOINTS = {
    "dependabot_alerts": "vulnerability-alerts",
    "dependabot_security_updates": "automated-security-fixes",
    "private_vulnerability_reporting": "private-vulnerability-reporting",
    "codeql": "code-scanning/default-setup",
}


@dataclass
class Plan:
    policy: dict[str, Any]
    states: dict[str, str] = field(default_factory=dict)

    @property
    def pending(self) -> list[str]:
        return [key for key, status in self.states.items() if status == "enable"]

    @property
    def unsupported(self) -> bool:
        return "unsupported" in self.states.values()


def read_state(
    name: str, key: str, private: bool, analysis: dict[str, Any], admin: bool
) -> str:
    if key in SCANNING:
        entry = analysis.get(SCANNING[key])
        if entry is None and private and admin:
            return "unsupported"
        state = entry.get("status") if isinstance(entry, dict) else None
        if state in ("enabled", "disabled"):
            return "enabled" if state == "enabled" else "enable"
        raise GitHubError("malformed", f"GitHub did not report {key}.")
    if key == "private_vulnerability_reporting" and private:
        return "unsupported"
    try:
        reply = github.request("GET", f"repos/{name}/{ENDPOINTS[key]}")
    except GitHubError as exc:
        if exc.fatal:
            raise
        if key == "dependabot_alerts" and exc.status == 404 and admin:
            return "enable"
        if exc.status == 403 and (
            "upgrade to github" in str(exc).lower()
            or (
                key == "codeql"
                and private
                and "code scanning is not enabled" in str(exc).lower()
            )
        ):
            return "unsupported"
        raise
    if key == "dependabot_alerts" and reply is None:
        return "enabled"
    if isinstance(reply, dict):
        if key == "codeql":
            state = reply.get("state")
            if state == "configured":
                return "enabled"
            if state == "not-configured":
                if not reply.get("languages"):
                    return "unsupported"
                # Do not replace advanced setup with default setup.
                try:
                    analyses = github.request(
                        "GET",
                        f"repos/{name}/code-scanning/analyses?tool_name=CodeQL&per_page=1",
                    )
                except GitHubError as exc:
                    if exc.status == 404 and "no analysis found" in str(exc).lower():
                        return "enable"
                    raise
                if not isinstance(analyses, list):
                    raise GitHubError(
                        "malformed", "Cannot verify existing CodeQL analyses."
                    )
                return "existing analysis" if analyses else "enable"
        elif isinstance(reply.get("enabled"), bool):
            if reply.get("paused"):
                raise GitHubError("paused", f"{key} is paused on GitHub.")
            return "enabled" if reply["enabled"] else "enable"
    raise GitHubError("malformed", f"Unexpected response for {key}.")


def inspect(
    name: str,
    policy: dict[str, Any],
    private: bool,
    analysis: dict[str, Any],
    admin: bool,
) -> Plan:
    plan = Plan(policy)
    wanted = {k for k in SECURITY_KEYS if policy.get(k)}
    if "push_protection" in wanted:
        wanted.add("secret_scanning")
    if "dependabot_security_updates" in wanted:
        wanted.add("dependabot_alerts")
    for key in SECURITY_KEYS:
        if key in wanted:
            plan.states[key] = read_state(name, key, private, analysis, admin)
    if (
        plan.states.get("secret_scanning") == "unsupported"
        and "push_protection" in wanted
    ):
        plan.states["push_protection"] = "unsupported"
    return plan


def enable(name: str, key: str) -> None:
    base = f"repos/{name}"
    if key in SCANNING:
        body = {"security_and_analysis": {SCANNING[key]: {"status": "enabled"}}}
        github.request("PATCH", base, body=body)
    elif key == "codeql":
        github.request(
            "PATCH", f"{base}/{ENDPOINTS[key]}", body={"state": "configured"}
        )
    else:
        github.request("PUT", f"{base}/{ENDPOINTS[key]}")
