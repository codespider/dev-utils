"""Exercise the real CLI with scripted GitHub responses only."""

import json

import pytest
from settings_support import Script, repo_body

from repo_organizer.settings import github

LIST = "repos/o/r/rulesets?includes_parents=true&per_page=100"
RULES = "repos/o/r/rulesets"
DETAIL = RULES + "/41"
META = {"name": "protect-default-branch", "target": "branch"}
SUMMARY = {**META, "id": 41, "source_type": "Repository", "source": "o/r"}
BODY = {
    **META,
    "bypass_actors": [],
    "enforcement": "active",
    "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
    "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}],
}
FULL = {**SUMMARY, **BODY}
POLICY = "prevent_deletion=true\nprevent_force_push=true"
LIMIT = github.classify(
    403, {}, "Upgrade to GitHub Pro or make this repository public."
)


@pytest.fixture
def gh(monkeypatch):
    script = Script()
    monkeypatch.setattr(github, "request", script)
    yield script
    script.assert_done()


@pytest.fixture
def run(run_repo, tmp_path):
    def invoke(command="apply", policy=POLICY, baseline=False):
        file = tmp_path / "policy.toml"
        file.write_text(
            f"version=1\nbaseline={str(baseline).lower()}\n[protection]\n{policy}\n"
        )
        args = ["--yes"] if command == "apply" else []
        result = run_repo(
            "settings", command, "o/r", "--config", str(file), "--json", *args
        )
        return result

    return invoke


def record(result):
    return json.loads(result.stdout)["repositories"][0]


@pytest.mark.parametrize("command,code", [("audit", 3), ("plan", 0)])
def test_plan_creation(gh, run, command, code):
    gh.get("o/r").expect("GET", LIST, [])
    result = run(command)
    assert result.exit_code == code
    assert record(result)["protection"]["create_body"] == BODY
    assert not gh.writes


def prepare(gh):
    gh.get("o/r").expect("GET", LIST, []).get("o/r").expect("GET", LIST, [])


def test_create_and_repeat(gh, run):
    prepare(gh)
    gh.expect("POST", RULES, {"id": 41}, body=BODY).expect("GET", DETAIL, FULL)
    assert record(run())["protection"]["status"] == "created"
    gh.get("o/r").expect("GET", LIST, [SUMMARY]).expect("GET", DETAIL, FULL)
    assert record(run())["status"] == "compliant"
    assert len(gh.writes) == 1


@pytest.mark.parametrize(
    "change",
    [{"rules": []}, {"id": 42}, {"bypass_actors": [{}]}, {"enforcement": "disabled"}],
)
def test_verify_wrong(gh, run, change):
    prepare(gh)
    gh.expect("POST", RULES, {"id": 41}, body=BODY).expect("GET", DETAIL, FULL | change)
    result = run()
    assert result.exit_code == 1
    assert record(result)["status"] == "unverified"
    assert len(gh.writes) == 1


def test_appeared(gh, run):
    gh.get("o/r").expect("GET", LIST, []).get("o/r").expect("GET", LIST, [SUMMARY])
    assert run().exit_code == 1
    assert not gh.writes


@pytest.mark.parametrize(
    "policy",
    ["mode='unmanaged'", POLICY + "\n[overrides.'O/R'.protection]\nmode='unmanaged'"],
)
def test_unmanaged(gh, run, policy):
    gh.get("o/r")
    assert run(policy=policy).exit_code == 0


@pytest.mark.parametrize(
    "policy",
    [
        "required_approvals=11",
        "required_approvals=true",
        "prevent_push=true",
        "name=''",
        "required_checks=[{context='a',integration_id=false}]",
        "required_checks=['a','a']",
        "allowed_merge_methods=['bad']",
        "require_pull_request=false\nrequired_approvals=1",
        "require_pull_request=false\n[overrides.'o/r'.protection]\nrequired_approvals=1",
    ],
)
def test_invalid(gh, run, policy):
    assert run(policy=policy).exit_code == 2
    assert not gh.calls


@pytest.mark.parametrize("mode,code", [("auto", 0), ("required", 1)])
def test_limit(gh, run, mode, code):
    gh.get("o/r").expect("GET", LIST, error=LIMIT)
    if mode == "auto":
        gh.get("o/r").expect(
            "PATCH", "repos/o/r", {}, body={"delete_branch_on_merge": True}
        ).get("o/r", delete_branch_on_merge=True)
    result = run(policy=POLICY + f"\nmode='{mode}'", baseline=True)
    assert result.exit_code == code
    assert record(result)["protection"]["status"] == (
        "unsupported" if code == 0 else "blocked"
    )


def test_write_limit(gh, run):
    prepare(gh)
    gh.expect("POST", RULES, error=LIMIT, body=BODY)
    assert record(run())["status"] == "skipped"


def test_permission(gh, run):
    gh.get("o/r").expect("GET", LIST, error=github.classify(403, {}, "Forbidden"))
    result = run()
    assert result.exit_code == 1
    assert "unsupported" not in result.stdout


def test_inherited(gh, run):
    gh.get("o/r").expect("GET", LIST, [SUMMARY | {"source_type": "Organization"}])
    plan = record(run("plan"))["protection"]
    assert "Inherited" in str(plan["notes"])
    assert plan["status"] == "create"


@pytest.mark.parametrize(
    "change",
    [
        {"conditions": {}},
        {"bypass_actors": None},
        {"enforcement": "evaluate"},
        {"source": "other/r"},
    ],
)
def test_incompatible(gh, run, change):
    gh.get("o/r").expect("GET", LIST, [SUMMARY]).expect("GET", DETAIL, FULL | change)
    assert run(baseline=True).exit_code == 1
    assert not gh.writes


def test_duplicate(gh, run):
    gh.get("o/r").expect("GET", LIST, [SUMMARY, SUMMARY])
    assert run().exit_code == 1


def test_existing_rules_are_preserved(gh, run):
    full = FULL | {
        "rules": [
            {"type": "required_signatures"},
            {
                "type": "pull_request",
                "parameters": {
                    "required_approving_review_count": 2,
                    "require_extra_approval_for_unattributed_changes": True,
                },
            },
            {
                "type": "required_status_checks",
                "parameters": {
                    "required_status_checks": [
                        {"context": "lint", "integration_id": 15368}
                    ]
                },
            },
        ]
    }
    for _ in range(2):
        gh.get("o/r").expect("GET", LIST, [SUMMARY]).expect("GET", DETAIL, full)
    assert (
        run(policy="require_pull_request=true\nrequired_checks=['lint']").exit_code == 0
    )
    result = run(policy="required_approvals=0\nrequired_checks=['CI result']")
    assert result.exit_code == 1
    plan = record(result)["protection"]
    assert plan["weakens"] == ["required_approvals"]
    assert "blocks merging" in str(plan["notes"])
    assert not gh.writes


def test_check_binding(gh, run):
    gh.get("o/r").expect("GET", LIST, [])
    check = {"context": "CI result", "integration_id": 15368}
    result = run(
        "plan",
        "required_checks=[{context='CI result', integration_id=15368}]\n"
        "strict_status_checks=true",
    )
    rule = record(result)["protection"]["create_body"]["rules"][0]
    assert rule["parameters"]["required_status_checks"] == [check]
    assert rule["parameters"]["strict_required_status_checks_policy"] is True


def test_baseline_explains_scope(gh, run_repo):
    gh.get("o/r", delete_branch_on_merge=True)
    result = run_repo("settings", "audit", "o/r", "--baseline-only")
    assert result.exit_code == 0
    assert "Branch protection is not checked" in result.stdout


def test_no_admin(gh, run):
    gh.get("o/r", admin=False).expect("GET", LIST, [])
    assert run().exit_code == 1
    assert not gh.writes


def test_both_writes(gh, run):
    prepare(gh)
    gh.expect("POST", RULES, {"id": 41}, body=BODY).expect("GET", DETAIL, FULL)
    gh.get("o/r").expect(
        "PATCH", "repos/o/r", {}, body={"delete_branch_on_merge": True}
    )
    gh.get("o/r", delete_branch_on_merge=True)
    result = run(baseline=True)
    assert result.exit_code == 0
    assert record(result)["protection"]["status"] == "created"


def test_packaged_policy(gh, run_repo):
    def inspect_repo(rules, **values):
        repo = repo_body("o/r", delete_branch_on_merge=True, **values)
        repo["security_and_analysis"] = {
            key: {"status": "enabled"}
            for key in ("secret_scanning", "secret_scanning_push_protection")
        }
        gh.expect("GET", "repos/o/r", repo).expect("GET", LIST, rules)
        if rules:
            gh.expect("GET", DETAIL, SUMMARY | body)
        gh.expect("GET", "repos/o/r/vulnerability-alerts", None)
        gh.expect("GET", "repos/o/r/automated-security-fixes", {"enabled": True})
        gh.expect("GET", "repos/o/r/private-vulnerability-reporting", {"enabled": True})
        gh.expect(
            "GET", "repos/o/r/code-scanning/default-setup", {"state": "configured"}
        )

    inspect_repo([])
    args = ["o/r", "--json"]
    result = run_repo("settings", "plan", *args)
    assert result.exit_code == 0
    assert {c["setting"]: c["to"] for c in record(result)["changes"]} == {
        "has_wiki": False,
        "has_projects": False,
        "allow_merge_commit": False,
        "allow_rebase_merge": False,
    }
    body = record(result)["protection"]["create_body"]
    assert len(body["rules"]) == 5
    rules = {rule["type"]: rule.get("parameters") for rule in body["rules"]}
    assert rules["pull_request"]["allowed_merge_methods"] == ["squash"]
    assert rules["pull_request"]["require_extra_approval_for_unattributed_changes"]
    assert rules["required_status_checks"]["required_status_checks"] == [
        {"context": "CI result", "integration_id": 15368}
    ]
    inspect_repo(
        [SUMMARY],
        has_wiki=False,
        has_projects=False,
        allow_merge_commit=False,
        allow_rebase_merge=False,
    )
    assert run_repo("settings", "audit", *args).exit_code == 0
