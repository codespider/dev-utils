"""Security settings and implicit packaged defaults."""

import json

import pytest
from settings_support import Script, repo_body

from repo_organizer.errors import UsageProblem
from repo_organizer.settings import config, github, security, service

BASE = "repos/o/r"
REPORT = BASE + "/private-vulnerability-reporting"


@pytest.fixture
def gh(monkeypatch):
    script = Script()
    monkeypatch.setattr(github, "request", script)
    monkeypatch.setattr(service, "_sleep", lambda _: None)
    yield script
    script.assert_done()


@pytest.fixture
def run(run_repo, tmp_path):
    def invoke(text, command="apply"):
        file = tmp_path / "config.toml"
        file.write_text("version=1\n[security]\n" + text)
        flags = ["--yes"] if command == "apply" else []
        return run_repo(
            "settings", command, "o/r", "--config", str(file), "--json", *flags
        )

    return invoke


@pytest.mark.parametrize(
    "item",
    [
        {"codeql": 1},
        {"mode": "all"},
        {"invalid": True},
        {"push_protection": True, "secret_scanning": False},
        {"dependabot_security_updates": True, "dependabot_alerts": False},
    ],
)
def test_invalid(item):
    with pytest.raises(UsageProblem):
        config.parse({"version": 1, "security": item})


def test_ignore_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "default.toml").write_text("malformed")
    assert config.load(None).security["codeql"]


def test_options_conflict(run_repo, gh):
    assert (
        run_repo(
            "settings", "plan", "o/r", "--config", "no", "--baseline-only"
        ).exit_code
        == 2
    )
    assert not gh.calls


def test_security_only_apply_and_repeat(gh, run):
    for _ in range(2):
        gh.get("o/r").expect("GET", REPORT, {"enabled": False})
    gh.get("o/r").expect("PUT", REPORT).get("o/r").expect(
        "GET", REPORT, {"enabled": True}
    )
    result = run("private_vulnerability_reporting=true")
    assert result.exit_code == 0
    assert json.loads(result.stdout)["repositories"][0]["status"] == "applied"
    gh.get("o/r").expect("GET", REPORT, {"enabled": True})
    assert run("private_vulnerability_reporting=true").exit_code == 0
    assert len(gh.writes) == 1


def test_drift(gh, run):
    for state in (False, True):
        gh.get("o/r").expect("GET", REPORT, {"enabled": state})
    result = run("private_vulnerability_reporting=true")
    assert "changed-since-plan" in result.stdout
    assert not gh.writes


def test_verification_failure(gh, run):
    for _ in range(2):
        gh.get("o/r").expect("GET", REPORT, {"enabled": False})
    gh.get("o/r").expect("PUT", REPORT)
    for _ in range(4):
        gh.get("o/r").expect("GET", REPORT, {"enabled": False})
    result = run("private_vulnerability_reporting=true")
    assert result.exit_code == 1
    assert len(gh.writes) == 1


def test_secret_scanning_order(gh, run):
    def state(scanning, push):
        return repo_body() | {
            "security_and_analysis": {
                "secret_scanning": {"status": scanning},
                "secret_scanning_push_protection": {"status": push},
            }
        }

    for _ in range(3):
        gh.expect("GET", BASE, state("disabled", "disabled"))
    for key, push in [
        ("secret_scanning", "disabled"),
        ("secret_scanning_push_protection", "enabled"),
    ]:
        if push == "enabled":
            gh.expect("GET", BASE, state("enabled", "disabled"))
        gh.expect(
            "PATCH",
            BASE,
            {},
            body={"security_and_analysis": {key: {"status": "enabled"}}},
        )
        gh.expect("GET", BASE, state("enabled", push))
    assert run("push_protection=true").exit_code == 0


@pytest.mark.parametrize("mode,code", [("auto", 0), ("required", 1)])
def test_private(gh, run, mode, code):
    gh.expect("GET", BASE, repo_body() | {"private": True})
    result = run(f"mode='{mode}'\nprivate_vulnerability_reporting=true")
    assert result.exit_code == code
    assert "unsupported" in result.stdout
    assert not gh.writes


def test_overrides(gh, run):
    gh.get("o/r")
    assert (
        run("codeql=true\n[overrides.'O/R'.security]\nmode='unmanaged'").exit_code == 0
    )


def test_alerts_and_updates(gh, run):
    gh.get("o/r").expect(
        "GET",
        BASE + "/vulnerability-alerts",
        error=github.classify(404, {}, "Not Found"),
    )
    gh.expect("GET", BASE + "/automated-security-fixes", {"enabled": False})
    result = run("dependabot_security_updates=true", "audit")
    assert result.exit_code == 3
    assert json.loads(result.stdout)["repositories"][0]["security"] == {
        "dependabot_security_updates": "enable",
        "dependabot_alerts": "enable",
    }
    assert not gh.writes


@pytest.mark.parametrize("existing", [True, False])
def test_codeql(gh, run, existing):
    gh.get("o/r").expect(
        "GET",
        BASE + "/code-scanning/default-setup",
        {"state": "not-configured", "languages": ["python"]},
    )
    gh.expect(
        "GET",
        BASE + "/code-scanning/analyses?tool_name=CodeQL&per_page=1",
        [{"id": 3}] if existing else [],
    )
    result = run("codeql=true", "audit")
    assert result.exit_code == (0 if existing else 3)
    assert not gh.writes


def test_auth_failure(gh, run):
    gh.get("o/r").expect("GET", REPORT, error=github.classify(403, {}, "Forbidden"))
    assert run("private_vulnerability_reporting=true").exit_code == 1
    assert not gh.writes


def test_codeql_write(gh):
    gh.expect(
        "PATCH", BASE + "/code-scanning/default-setup", {}, body={"state": "configured"}
    )
    security.enable("o/r", "codeql")
