"""``repo settings audit | plan | apply`` behaviour against a scripted GitHub."""

from __future__ import annotations

import json

import pytest
from settings_support import Script, error, repo_body

from repo_organizer.settings import cli as settings_cli
from repo_organizer.settings import github, service

PATCH_BODY = {"delete_branch_on_merge": True}


@pytest.fixture
def gh(monkeypatch):
    script = Script()
    monkeypatch.setattr(github, "request", script)
    return script


@pytest.fixture(autouse=True)
def sleeps(monkeypatch):
    """Record verification delays instead of sleeping."""
    seen: list[float] = []
    monkeypatch.setattr(service, "_sleep", seen.append)
    return seen


@pytest.fixture
def run(run_repo):
    def runner(*args, input=None):
        if "--config" not in args and args:
            args = (*args, "--baseline-only")
        return run_repo("settings", *args, input=input)

    return runner


@pytest.fixture
def tty(monkeypatch):
    monkeypatch.setattr(settings_cli, "_interactive", lambda: True)


def write_config(tmp_path, text):
    path = tmp_path / "settings.toml"
    path.write_text(text)
    return str(path)


def changed_flow(gh, name="o/r", *, id=1):
    """Queue the four requests of one successful change."""
    gh.get(name, id=id)  # inspect
    gh.get(name, id=id)  # pre-write re-read
    gh.expect("PATCH", f"repos/{name}", {}, body=PATCH_BODY)
    gh.expect(
        "GET", f"repos/{name}", repo_body(name, id=id, delete_branch_on_merge=True)
    )


# ------------------------------------------------------------- read-only


def test_plan_shows_changes_and_exits_zero(run, gh):
    gh.get("o/r")
    result = run("plan", "o/r")
    assert result.exit_code == 0, result.stderr
    assert "delete_branch_on_merge" in result.stdout
    assert "false -> true" in result.stdout
    assert "Changes required        1" in result.stdout
    assert gh.writes == []


def test_audit_exits_3_on_drift_and_0_when_compliant(run, gh):
    gh.get("o/r").get("o/ok", delete_branch_on_merge=True)
    assert run("audit", "o/r").exit_code == 3
    assert run("audit", "o/ok").exit_code == 0
    assert gh.writes == []


def test_failure_outranks_drift(run, gh):
    gh.get("o/a")
    gh.expect("GET", "repos/o/b", error=error("not-found", "Not found"))
    result = run("audit", "o/a", "o/b")
    assert result.exit_code == 1
    assert "Not found" in result.stdout


def test_audit_and_plan_agree(run, gh):
    for _ in range(2):
        gh.get("o/r", has_wiki=True)
    cfg = None
    plan = json.loads(run("plan", "--json", "o/r").stdout)
    audit = json.loads(run("audit", "--json", "o/r").stdout)
    assert plan["repositories"] == audit["repositories"]
    assert plan["command"] == "plan" and audit["command"] == "audit"
    assert cfg is None


def test_baseline_only_touches_only_delete_branch_on_merge(run, gh):
    gh.get("o/r", allow_merge_commit=True, has_wiki=True, has_issues=False)
    result = json.loads(run("plan", "--json", "o/r").stdout)
    (repo,) = result["repositories"]
    assert [c["setting"] for c in repo["changes"]] == ["delete_branch_on_merge"]
    assert [c[:2] for c in gh.calls] == [("GET", "repos/o/r")]


# ------------------------------------------------------------------ apply


def test_apply_yes_sends_minimal_patch_and_verifies(run, gh):
    changed_flow(gh)
    result = run("apply", "--yes", "o/r")
    assert result.exit_code == 0, result.stderr
    gh.assert_done()
    assert gh.writes == [("PATCH", "repos/o/r", PATCH_BODY)]
    assert "ok" in result.stdout and "Applied" in result.stdout


def test_apply_with_nothing_to_do_asks_nothing_and_reads_once(run, gh):
    gh.get("o/r", delete_branch_on_merge=True)
    result = run("apply", "o/r")  # no --yes, not interactive: must not matter
    assert result.exit_code == 0
    assert len(gh.calls) == 1
    assert "Already compliant" in result.stdout


def test_apply_without_terminal_or_yes_refuses(run, gh):
    gh.get("o/r")
    result = run("apply", "o/r")
    assert result.exit_code == 2
    assert "--yes" in result.stderr
    assert gh.writes == []


def test_decline_exits_1_without_writing(run, gh, tty):
    gh.get("o/r")
    result = run("apply", "o/r", input="n\n")
    assert result.exit_code == 1
    assert "Aborted" in result.stderr
    assert gh.writes == []


def test_one_confirmation_for_the_whole_batch(run, gh, tty):
    for name, rid in (("o/a", 1), ("o/b", 2), ("o/c", 3)):
        gh.get(name, id=rid)
    for name, rid in (("o/a", 1), ("o/b", 2), ("o/c", 3)):
        gh.get(name, id=rid)
        gh.expect("PATCH", f"repos/{name}", {}, body=PATCH_BODY)
        gh.expect(
            "GET", f"repos/{name}", repo_body(name, id=rid, delete_branch_on_merge=True)
        )
    result = run("apply", "o/a", "o/b", "o/c", input="y\n")
    assert result.exit_code == 0, result.stderr
    assert result.stderr.count("Apply these changes") == 1
    assert len(gh.writes) == 3


def test_repeated_apply_is_idempotent(run, gh):
    changed_flow(gh)
    assert run("apply", "--yes", "o/r").exit_code == 0
    gh.calls.clear()
    gh.get("o/r", delete_branch_on_merge=True)  # state after the first run
    assert run("apply", "--yes", "o/r").exit_code == 0
    assert gh.writes == []
    assert len(gh.calls) == 1


def test_compliant_repositories_are_not_written_or_reread(run, gh):
    gh.get("o/a", id=1, delete_branch_on_merge=True)
    gh.get("o/b", id=2)
    gh.get("o/b", id=2)
    gh.expect("PATCH", "repos/o/b", {}, body=PATCH_BODY)
    gh.expect("GET", "repos/o/b", repo_body("o/b", id=2, delete_branch_on_merge=True))
    assert run("apply", "--yes", "o/a", "o/b").exit_code == 0
    assert [c for c in gh.calls if c[1] == "repos/o/a"] == [("GET", "repos/o/a", None)]


# ----------------------------------------------- drift between plan and write


@pytest.mark.parametrize(
    ("fresh", "status", "reason"),
    [
        (
            repo_body("o/r", delete_branch_on_merge=True),
            "changed-since-plan",
            "settings changed",
        ),
        (
            repo_body("o/r", id=99),
            "changed-since-plan",
            "identity changed (ID 1 -> 99)",
        ),
        (repo_body("o/new-name"), "changed-since-plan", "renamed or transferred"),
        (repo_body("o/r", admin=False), "blocked", "permission is no longer confirmed"),
        (repo_body("o/r", admin=None), "blocked", "permission is no longer confirmed"),
        (repo_body("o/r", archived=True), "changed-since-plan", "now archived"),
    ],
)
def test_pre_write_drift_skips_the_repository(run, gh, fresh, status, reason):
    gh.get("o/r")
    gh.expect("GET", "repos/o/r", fresh)
    result = run("apply", "--yes", "--json", "o/r")
    assert result.exit_code == 1
    assert gh.writes == []
    (repo,) = json.loads(result.stdout)["repositories"]
    assert repo["status"] == status
    assert reason in repo["errors"][0]


def test_unverified_when_github_ignores_the_write(run, gh):
    gh.get("o/r").get("o/r")
    gh.expect("PATCH", "repos/o/r", {}, body=PATCH_BODY)
    for _ in service.VERIFY_DELAYS:
        gh.get("o/r")  # still false after every bounded retry
    gh.get("o/r")
    result = run("apply", "--yes", "--json", "o/r")
    assert result.exit_code == 1
    (repo,) = json.loads(result.stdout)["repositories"]
    assert repo["status"] == "unverified"


def test_independent_repositories_continue_after_a_failure(run, gh):
    for name, rid in (("o/a", 1), ("o/b", 2), ("o/c", 3)):
        gh.get(name, id=rid)
    changed = lambda n, i: (  # noqa: E731
        gh.get(n, id=i),
        gh.expect("PATCH", f"repos/{n}", {}, body=PATCH_BODY),
        gh.expect("GET", f"repos/{n}", repo_body(n, id=i, delete_branch_on_merge=True)),
    )
    changed("o/a", 1)
    gh.get("o/b", id=2)
    gh.expect(
        "PATCH",
        "repos/o/b",
        body=PATCH_BODY,
        error=error("permission", "Permission denied"),
    )
    changed("o/c", 3)
    result = run("apply", "--yes", "--json", "o/a", "o/b", "o/c")
    assert result.exit_code == 1
    statuses = {
        r["name"]: r["status"] for r in json.loads(result.stdout)["repositories"]
    }
    assert statuses == {"o/a": "applied", "o/b": "failed", "o/c": "applied"}


def test_rate_limit_stops_everything(run, gh):
    gh.get("o/a", id=1).get("o/b", id=2)
    gh.get("o/a", id=1)
    gh.expect(
        "PATCH", "repos/o/a", body=PATCH_BODY, error=error("rate-limited", "limit")
    )
    result = run("apply", "--yes", "--json", "o/a", "o/b")
    assert result.exit_code == 1
    statuses = {
        r["name"]: r["status"] for r in json.loads(result.stdout)["repositories"]
    }
    assert statuses == {"o/a": "failed", "o/b": "not-attempted"}
    gh.assert_done()


def test_authentication_failure_during_inspection_stops_the_run(run, gh):
    gh.expect("GET", "repos/o/a", error=error("not-authenticated", "gh auth login"))
    result = run("plan", "--json", "o/a", "o/b")
    assert result.exit_code == 1
    statuses = [r["status"] for r in json.loads(result.stdout)["repositories"]]
    assert statuses == ["failed", "not-attempted"]
    assert len(gh.calls) == 1


# -------------------------------------------------------------- permissions


@pytest.mark.parametrize(("admin", "word"), [(False, "missing"), (None, "confirmed")])
def test_plan_reports_appliability_and_apply_blocks(run, gh, admin, word):
    gh.get("o/r", admin=admin)
    plan = run("plan", "o/r")
    assert plan.exit_code == 0
    assert "cannot apply" in plan.stdout and word in plan.stdout
    gh.get("o/r", admin=admin)
    applied = run("apply", "--yes", "o/r")
    assert applied.exit_code == 1
    assert gh.writes == []


def test_apply_where_nothing_is_appliable_does_not_prompt(run, gh):
    gh.get("o/r", admin=False)
    result = run("apply", "o/r")  # no --yes and no terminal: still not a usage error
    assert result.exit_code == 1
    assert "cannot apply" in result.stdout
    assert gh.writes == []


def test_malformed_discovery_names_are_rejected(run, gh):
    gh.expect("GET", "user", {"login": "me"})
    gh.expect(
        "GET",
        "user/repos?affiliation=owner&per_page=100",
        [{"full_name": "me/../x y", "archived": False, "fork": False}],
    )
    result = run("plan", "--all")
    assert result.exit_code == 1
    assert "invalid repository name" in result.stderr


def test_unreadable_settings_are_reported_not_assumed(run, gh):
    body = repo_body("o/r")
    del body["delete_branch_on_merge"]
    gh.expect("GET", "repos/o/r", body)
    result = run("plan", "o/r")
    assert "not reported by GitHub" in result.stdout
    assert "Already compliant" not in result.stdout


# ------------------------------------------------------------------ config


def test_config_limits_and_overrides(run, gh, tmp_path):
    cfg = write_config(
        tmp_path,
        "version = 1\n[repository]\nhas_wiki = false\nhas_projects = false\n"
        '[overrides."o/b".repository]\nhas_projects = true\n',
    )
    gh.get("o/a", id=1).get("o/b", id=2)
    result = json.loads(run("plan", "--json", "--config", cfg, "o/a", "o/b").stdout)
    changes = {
        r["name"]: {c["setting"]: c["to"] for c in r["changes"]}
        for r in result["repositories"]
    }
    assert changes == {
        "o/a": {"has_wiki": False, "has_projects": False},
        "o/b": {"has_wiki": False},
    }


def test_patch_contains_only_differing_configured_settings(run, gh, tmp_path):
    cfg = write_config(
        tmp_path,
        "version = 1\n[repository]\nallow_merge_commit = false\nhas_wiki = true\n",
    )
    body = {"allow_merge_commit": False}
    gh.get("o/r").get("o/r")
    gh.expect("PATCH", "repos/o/r", {}, body=body)
    gh.expect("GET", "repos/o/r", repo_body("o/r", allow_merge_commit=False))
    assert run("apply", "--yes", "--config", cfg, "o/r").exit_code == 0
    assert gh.writes == [("PATCH", "repos/o/r", body)]


def test_last_merge_method_cannot_be_disabled(run, gh, tmp_path):
    cfg = write_config(
        tmp_path,
        "version = 1\n[repository]\n"
        "allow_squash_merge = false\nallow_merge_commit = false\n",
    )
    gh.get("o/r", allow_rebase_merge=False)
    result = run("apply", "--yes", "--config", cfg, "o/r")
    assert result.exit_code == 1
    assert "merge method" in result.stdout
    assert gh.writes == []


def test_unused_override_is_mentioned_not_fatal(run, gh, tmp_path):
    cfg = write_config(
        tmp_path, 'version = 1\n[overrides."o/zzz".repository]\nhas_wiki = true\n'
    )
    gh.get("o/r")
    result = run("plan", "--config", cfg, "o/r")
    assert result.exit_code == 0
    assert "o/zzz" in result.stderr


# ------------------------------------------- validation before any request


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--all", "--config", "{bad}"],
        ["--all", "--exclude", "a/b/c"],
        ["--owner", "o"],
        ["o/r", "--all"],
        ["o/r", "--config", "{bad}"],
        ["o/r", "--config", "{missing}"],
    ],
)
def test_invalid_input_makes_no_request(run, gh, tmp_path, args):
    bad = write_config(tmp_path, "version = 1\nunknown = 1\n")
    args = [
        bad if a == "{bad}" else str(tmp_path / "nope") if a == "{missing}" else a
        for a in args
    ]
    for command in ("audit", "plan", "apply"):
        result = run(command, *args)
        assert result.exit_code == 2, (command, result.stderr)
        assert result.stdout == ""
    assert gh.calls == []


# ------------------------------------------------------- archived and forks


def test_explicit_archived_is_skipped_and_fork_is_processed(run, gh):
    gh.get("o/forked", id=2, delete_branch_on_merge=True)
    gh.get("o/old", id=1, archived=True)
    result = run("plan", "--json", "o/old", "o/forked")
    assert result.exit_code == 0
    statuses = {
        r["name"]: r["status"] for r in json.loads(result.stdout)["repositories"]
    }
    assert statuses == {"o/forked": "compliant", "o/old": "skipped"}


def test_same_repository_seen_twice_is_processed_once(gh):
    from repo_organizer.settings import config

    gh.get("o/a", id=5).get("O/a", id=5)
    outcomes = service.inspect_all(["o/a", "O/a"], config.Config(True, {}, {}))
    assert [o.status for o in outcomes] == ["changes", "skipped"]
    assert "same repository as o/a" in outcomes[1].skipped[0]


def test_discovery_then_plan_end_to_end(run, gh):
    gh.expect("GET", "user", {"login": "me"})
    gh.expect(
        "GET",
        "user/repos?affiliation=owner&per_page=100",
        [
            {"full_name": "me/b", "archived": False, "fork": False},
            {"full_name": "me/a", "archived": False, "fork": False},
            {"full_name": "me/old", "archived": True, "fork": False},
        ],
    )
    gh.get("me/a", id=1).get("me/b", id=2, delete_branch_on_merge=True)
    result = run("plan", "--all")
    assert result.exit_code == 0
    assert result.stdout.index("me/a") < result.stdout.index("me/b")
    assert "me/old  archived" in result.stdout


# ------------------------------------------------------------------ output


def test_json_is_deterministic_clean_and_prompt_free(run, gh, tmp_path):
    for _ in range(2):
        gh.get("o/r")
    first = run("plan", "--json", "o/r").stdout
    second = run("plan", "--json", "o/r").stdout
    assert first == second
    assert "\x1b" not in first
    doc = json.loads(first)
    assert set(doc) == {"version", "command", "repositories", "not_selected", "summary"}
    changed_flow(gh)
    applied = run("apply", "--yes", "--json", "o/r")
    assert json.loads(applied.stdout)["summary"]["applied"] == 1
    assert "Apply these changes" not in applied.stdout


def test_json_apply_prompt_goes_to_stderr(run, gh, tty):
    gh.get("o/r")
    result = run("apply", "--json", "o/r", input="n\n")
    assert result.exit_code == 1
    assert result.stdout.strip() == "" or "Apply these" not in result.stdout
    assert "Apply these changes" in result.stderr


def test_plain_output_has_no_escape_codes_when_redirected(run, gh):
    gh.get("o/r")
    assert "\x1b" not in run("plan", "o/r").stdout


def test_credentials_in_errors_are_redacted(run, gh):
    secret = "ghp_" + "a1B2c3D4e5F6g7H8i9J0"
    gh.expect("GET", "repos/o/r", error=error("transient", f"failed with {secret}"))
    result = run("plan", "o/r")
    assert secret not in result.stdout + result.stderr


def test_interrupt_reports_what_was_changed_and_exits_130(run, gh, monkeypatch):
    gh.get("o/r")

    def interrupted(outcomes):
        outcomes[0].status = "applied"
        raise KeyboardInterrupt

    monkeypatch.setattr(service, "apply_all", interrupted)
    result = run("apply", "--yes", "o/r")
    assert result.exit_code == 130
    assert "already changed: o/r" in result.stderr


# ----------------------------------------------------- isolation and routing


def test_runs_without_a_root_or_git(run, gh, monkeypatch, tmp_path):
    monkeypatch.setenv("REPO_HOME", str(tmp_path / "does-not-exist"))
    monkeypatch.setenv("PATH", "")  # a Git process could not even start
    gh.get("o/r")
    result = run("plan", "o/r")
    assert result.exit_code == 0, result.stderr


def test_settings_is_part_of_the_repo_command(run_repo, run_repo_proc, tmp_path):
    assert "settings" in run_repo("--help").stdout
    result = run_repo_proc("settings", "--help", cwd=tmp_path)
    assert result.exit_code == 0
    for word in ("audit", "plan", "apply"):
        assert word in result.stdout
    for sub, flag in (("plan", "--owner"), ("audit", "--all"), ("apply", "--yes")):
        out = run_repo_proc("settings", sub, "--help", cwd=tmp_path).stdout
        assert flag in out
        for option in ("--exclude", "--include-forks", "--config", "--json"):
            assert option in out


# ------------------------------------------------- review findings (regression)


def discovery(gh, *repos):
    gh.expect("GET", "user", {"login": "o"})
    gh.expect(
        "GET",
        "user/repos?affiliation=owner&per_page=100",
        [{"full_name": n, "id": i, "archived": False, "fork": False} for n, i in repos],
    )


def statuses(result):
    return {r["name"]: r["status"] for r in json.loads(result.stdout)["repositories"]}


def test_transfer_between_discovery_and_inspection_is_not_written(run, gh):
    discovery(gh, ("o/a", 1))
    gh.expect("GET", "repos/o/a", repo_body("other/b", id=1))
    result = run("apply", "--yes", "--json", "--all")
    assert result.exit_code == 1
    assert statuses(result) == {"o/a": "failed"}
    assert "other/b" in result.stdout
    assert gh.writes == []
    assert all("other/b" not in path for _, path, _ in gh.calls)
    gh.assert_done()


def test_replacement_after_discovery_is_not_written(run, gh):
    discovery(gh, ("o/a", 1))
    gh.get("o/a", id=99)  # same name, different repository
    result = run("apply", "--yes", "--json", "--all")
    assert result.exit_code == 1
    assert statuses(result) == {"o/a": "failed"}
    assert "ID changed since discovery" in result.stdout
    assert gh.writes == []


def test_explicit_redirect_to_another_owner_needs_deliberate_reselection(run, gh):
    gh.expect("GET", "repos/o/a", repo_body("x/a", id=1))
    result = run("apply", "--yes", "o/a")
    assert result.exit_code == 1
    assert "Select x/a explicitly" in result.stdout
    assert gh.writes == []


def test_exclusion_cannot_be_bypassed_by_canonicalisation(run, gh):
    discovery(gh, ("o/a", 1), ("o/secret", 2))
    gh.expect("GET", "repos/o/a", repo_body("o/secret", id=2))  # a became secret
    result = run("apply", "--yes", "--json", "--all", "--exclude", "secret")
    assert result.exit_code == 1
    assert statuses(result) == {"o/a": "failed"}
    assert gh.writes == []
    assert all(path != "repos/o/secret" for _, path, _ in gh.calls)


def test_case_only_canonicalisation_is_accepted(run, gh):
    discovery(gh, ("o/Repo", 1))
    gh.get("o/Repo", id=1)
    result = run("plan", "--json", "--all")
    assert result.exit_code == 0
    assert statuses(result) == {"o/Repo": "changes"}
    gh.expect("GET", "repos/O/REPO", repo_body("o/repo", id=1))  # explicit, cased
    result = run("plan", "--json", "O/REPO")
    assert result.exit_code == 0
    assert statuses(result) == {"o/repo": "changes"}


@pytest.mark.parametrize("kind", ["rate-limited", "not-authenticated"])
def test_fatal_inspection_failure_prevents_every_write(run, gh, tty, kind):
    gh.get("o/a", id=1)
    gh.expect("GET", "repos/o/b", error=error(kind, "stop"))
    result = run("apply", "--json", "o/a", "o/b", "o/c", input="y\n")
    assert result.exit_code == 1
    assert statuses(result) == {
        "o/a": "not-attempted",
        "o/b": "failed",
        "o/c": "not-attempted",
    }
    assert [c[0] for c in gh.calls] == ["GET", "GET"]  # nothing after the failure
    assert "Apply these" not in result.stderr  # no prompt
    assert json.loads(result.stdout)["repositories"][0]["changes"]  # plan preserved
    gh.assert_done()


@pytest.mark.parametrize("kind", ["rate-limited", "not-authenticated"])
def test_fatal_write_failure_stops_later_writes(run, gh, kind):
    for name, rid in (("o/a", 1), ("o/b", 2), ("o/c", 3)):
        gh.get(name, id=rid)
    gh.get("o/a", id=1)
    gh.expect("PATCH", "repos/o/a", {}, body=PATCH_BODY)
    gh.get("o/a", id=1, delete_branch_on_merge=True)
    gh.get("o/b", id=2)
    gh.expect("PATCH", "repos/o/b", body=PATCH_BODY, error=error(kind, "stop"))
    result = run("apply", "--yes", "--json", "o/a", "o/b", "o/c")
    assert result.exit_code == 1
    assert statuses(result) == {
        "o/a": "applied",
        "o/b": "failed",
        "o/c": "not-attempted",
    }
    gh.assert_done()


def test_non_fatal_inspection_failure_does_not_stop_others(run, gh):
    gh.expect("GET", "repos/o/a", error=error("not-found", "missing"))
    changed_flow(gh, "o/b", id=2)
    result = run("apply", "--yes", "--json", "o/a", "o/b")
    assert result.exit_code == 1
    assert statuses(result) == {"o/a": "failed", "o/b": "applied"}


def test_completely_unreadable_settings_are_not_compliant(run, gh):
    body = repo_body("o/r")
    del body["delete_branch_on_merge"]
    gh.expect("GET", "repos/o/r", body)
    result = run("audit", "--json", "o/r")
    assert result.exit_code == 3
    doc = json.loads(result.stdout)
    (repo,) = doc["repositories"]
    assert repo["status"] == "incomplete"
    assert repo["unreadable"] == ["delete_branch_on_merge"]
    assert doc["summary"]["compliant"] == 0
    assert doc["summary"]["incomplete"] == 1
    assert doc["summary"]["changes_required"] == 0
    assert doc["summary"]["failed"] == 0


def two_settings(tmp_path):
    return write_config(
        tmp_path,
        "version = 1\n[repository]\ndelete_branch_on_merge = true\nhas_wiki = false\n",
    )


def test_partially_unreadable_and_matching_is_incomplete(run, gh, tmp_path):
    body = repo_body("o/r", delete_branch_on_merge=True)
    del body["has_wiki"]
    gh.expect("GET", "repos/o/r", body)
    result = run("audit", "--json", "--config", two_settings(tmp_path), "o/r")
    assert result.exit_code == 3
    (repo,) = json.loads(result.stdout)["repositories"]
    assert (repo["status"], repo["unreadable"]) == ("incomplete", ["has_wiki"])


def test_partially_unreadable_with_drift_writes_only_readable_settings(
    run, gh, tmp_path
):
    cfg = two_settings(tmp_path)
    body = repo_body("o/r")
    del body["has_wiki"]
    gh.expect("GET", "repos/o/r", body)
    gh.expect("GET", "repos/o/r", body)  # pre-write re-read
    gh.expect("PATCH", "repos/o/r", {}, body=PATCH_BODY)
    gh.get("o/r", delete_branch_on_merge=True)
    result = run("apply", "--yes", "--json", "--config", cfg, "o/r")
    (repo,) = json.loads(result.stdout)["repositories"]
    assert (repo["status"], repo["unreadable"]) == ("applied", ["has_wiki"])
    assert gh.writes == [("PATCH", "repos/o/r", PATCH_BODY)]  # has_wiki untouched


def test_mixed_batch_outputs_and_exit_status_agree(run, gh):
    body = repo_body("o/inc", id=2)
    del body["delete_branch_on_merge"]
    gh.get("o/drift", id=3)
    gh.expect("GET", "repos/o/inc", body)
    gh.get("o/ok", id=1, delete_branch_on_merge=True)
    args = ("audit", "o/ok", "o/inc", "o/drift")
    as_json = run(*args, "--json")
    assert as_json.exit_code == 3
    summary = json.loads(as_json.stdout)["summary"]
    assert summary == {
        "selected": 3,
        "compliant": 1,
        "changes_required": 1,
        "incomplete": 1,
        "applied": 0,
        "unverified": 0,
        "skipped": 0,
        "failed": 0,
    }
    gh.get("o/drift", id=3)
    gh.expect("GET", "repos/o/inc", body)
    gh.get("o/ok", id=1, delete_branch_on_merge=True)
    text = run(*args)
    assert text.exit_code == 3
    shown = {
        line.split("  ")[1].strip(): int(line.split()[-1])
        for line in text.stdout.split("Summary")[1].strip().splitlines()
    }
    assert shown["Compliant"] == summary["compliant"]
    assert shown["Changes required"] == summary["changes_required"]
    assert shown["Incomplete inspection"] == summary["incomplete"]
    assert "Compliance could not be verified" in text.stdout


def test_plan_reports_incomplete_without_failing(run, gh):
    body = repo_body("o/r")
    del body["delete_branch_on_merge"]
    gh.expect("GET", "repos/o/r", body)
    result = run("plan", "o/r")
    assert result.exit_code == 0
    assert "Compliance could not be verified" in result.stdout


@pytest.mark.parametrize(
    "after",
    [
        repo_body("o/r", id=2, delete_branch_on_merge=True),
        repo_body("x/r", id=1, delete_branch_on_merge=True),
    ],
    ids=["replaced", "moved"],
)
def test_post_write_identity_mismatch_is_unverified(run, gh, after):
    gh.get("o/r").get("o/r")
    gh.expect("PATCH", "repos/o/r", {}, body=PATCH_BODY)
    gh.expect("GET", "repos/o/r", after)  # values match, identity does not
    result = run("apply", "--yes", "--json", "o/r")
    assert result.exit_code == 1
    (repo,) = json.loads(result.stdout)["repositories"]
    assert repo["status"] == "unverified"
    assert "after the write" in repo["errors"][0]


def test_apply_exits_1_when_nothing_is_readable(run, gh):
    body = repo_body("o/r")
    del body["delete_branch_on_merge"]
    gh.expect("GET", "repos/o/r", body)
    result = run("apply", "--yes", "--json", "o/r")
    assert result.exit_code == 1
    (repo,) = json.loads(result.stdout)["repositories"]
    assert (repo["status"], repo["unreadable"]) == (
        "incomplete",
        ["delete_branch_on_merge"],
    )
    assert "convergence could not be verified" in result.stderr
    assert gh.writes == []


def test_apply_applies_readable_changes_then_exits_1_for_unreadable(run, gh, tmp_path):
    cfg = two_settings(tmp_path)
    body = repo_body("o/r")
    del body["has_wiki"]
    gh.expect("GET", "repos/o/r", body)
    gh.expect("GET", "repos/o/r", body)
    gh.expect("PATCH", "repos/o/r", {}, body=PATCH_BODY)
    gh.get("o/r", delete_branch_on_merge=True)
    result = run("apply", "--yes", "--json", "--config", cfg, "o/r")
    assert result.exit_code == 1
    (repo,) = json.loads(result.stdout)["repositories"]
    assert (repo["status"], repo["unreadable"]) == ("applied", ["has_wiki"])
    assert json.loads(result.stdout)["summary"]["applied"] == 1
    assert "convergence could not be verified" in result.stderr


def test_audit_and_plan_exit_codes_unchanged_for_unreadable(run, gh):
    body = repo_body("o/r")
    del body["delete_branch_on_merge"]
    gh.expect("GET", "repos/o/r", body)
    gh.expect("GET", "repos/o/r", body)
    assert run("audit", "o/r").exit_code == 3
    assert run("plan", "o/r").exit_code == 0


# ------------------------------------------- bounded post-write verification


def patched(gh, name="o/r", *, id=1):
    """Queue inspect, pre-write read and the single PATCH."""
    gh.get(name, id=id).get(name, id=id)
    gh.expect("PATCH", f"repos/{name}", {}, body=PATCH_BODY)


def stale(gh, n, name="o/r", **kw):
    for _ in range(n):
        gh.get(name, **kw)  # delete_branch_on_merge still false


def fresh(gh, name="o/r", **kw):
    gh.get(name, delete_branch_on_merge=True, **kw)


def apply_json(run, *extra):
    result = run("apply", "--yes", "--json", *extra, "o/r")
    return result, json.loads(result.stdout)["repositories"][0]


def test_verification_succeeds_immediately_without_sleeping(run, gh, sleeps):
    patched(gh)
    fresh(gh)
    result, repo = apply_json(run)
    assert (result.exit_code, repo["status"]) == (0, "applied")
    assert sleeps == []
    assert len(gh.writes) == 1


@pytest.mark.parametrize(
    ("stale_reads", "delays"), [(1, [0.5]), (2, [0.5, 1.0]), (3, [0.5, 1.0, 2.0])]
)
def test_stale_reads_are_retried_on_the_schedule(run, gh, sleeps, stale_reads, delays):
    patched(gh)
    stale(gh, stale_reads)
    fresh(gh)
    result, repo = apply_json(run)
    assert (result.exit_code, repo["status"]) == (0, "applied")
    assert sleeps == delays
    assert len(gh.writes) == 1  # never a second PATCH
    gh.assert_done()


def test_missing_setting_then_present_succeeds(run, gh, sleeps):
    patched(gh)
    body = repo_body("o/r")
    del body["delete_branch_on_merge"]
    gh.expect("GET", "repos/o/r", body)
    fresh(gh)
    result, repo = apply_json(run)
    assert repo["status"] == "applied"
    assert sleeps == [0.5]


def test_permanent_mismatch_reports_expected_and_observed(run, gh, sleeps):
    patched(gh)
    stale(gh, 4)
    result, repo = apply_json(run)
    assert (result.exit_code, repo["status"]) == (1, "unverified")
    assert sleeps == [0.5, 1.0, 2.0]
    assert "not confirmed after 4 reads" in repo["errors"][0]
    assert "expected true, last observed false" in repo["errors"][0]
    assert len(gh.writes) == 1
    gh.assert_done()


def test_permanent_missing_setting_is_distinguished(run, gh, sleeps):
    patched(gh)
    body = repo_body("o/r")
    del body["delete_branch_on_merge"]
    for _ in range(4):
        gh.expect("GET", "repos/o/r", body)
    result, repo = apply_json(run)
    assert repo["status"] == "unverified"
    assert "absent from GitHub's response (expected true)" in repo["errors"][0]


def test_patch_response_is_reported_as_a_diagnostic(run, gh):
    gh.get("o/r").get("o/r")
    gh.expect("PATCH", "repos/o/r", {"delete_branch_on_merge": True}, body=PATCH_BODY)
    stale(gh, 4)
    _, repo = apply_json(run)
    assert (
        "the PATCH response reported delete_branch_on_merge=true" in repo["errors"][0]
    )


def test_identity_mismatch_during_a_retry_is_not_retried(run, gh, sleeps):
    patched(gh)
    stale(gh, 1)
    fresh(gh, id=2)  # replaced between reads
    result, repo = apply_json(run)
    assert (result.exit_code, repo["status"]) == (1, "unverified")
    assert "after the write" in repo["errors"][0]
    assert sleeps == [0.5]
    gh.assert_done()


@pytest.mark.parametrize("kind", ["rate-limited", "not-authenticated"])
def test_fatal_failure_during_a_retry_stops_everything(run, gh, sleeps, kind):
    gh.get("o/a", id=1).get("o/b", id=2)
    gh.get("o/a", id=1)
    gh.expect("PATCH", "repos/o/a", {}, body=PATCH_BODY)
    stale(gh, 1, "o/a", id=1)
    gh.expect("GET", "repos/o/a", error=error(kind, "stop"))
    result = run("apply", "--yes", "--json", "o/a", "o/b")
    assert result.exit_code == 1
    assert statuses(result) == {"o/a": "unverified", "o/b": "not-attempted"}
    assert "verification read failed" in result.stdout
    assert len(gh.writes) == 1
    gh.assert_done()


def test_summary_separates_unverified_writes_from_failures_and_incomplete(run, gh):
    def script():
        gh.get("o/a", id=1)
        gh.expect("GET", "repos/o/b", error=error("not-found", "missing"))
        gh.get("o/a", id=1)  # pre-write read
        gh.expect("PATCH", "repos/o/a", {}, body=PATCH_BODY)
        stale(gh, 4, "o/a", id=1)

    args = ("apply", "--yes", "o/a", "o/b")
    script()
    as_json = run(*args, "--json")
    assert as_json.exit_code == 1
    summary = json.loads(as_json.stdout)["summary"]
    assert (summary["unverified"], summary["failed"], summary["incomplete"]) == (
        1,
        1,
        0,
    )
    assert summary["applied"] == 0
    script()
    text = run(*args).stdout.split("Summary")[-1]
    assert "Write not verified      1" in text
    assert "Failed                  1" in text
    assert "Incomplete inspection   0" in text


@pytest.mark.parametrize(
    ("count", "word"), [(1, "1 repository?"), (2, "2 repositories?")]
)
def test_confirmation_message_is_grammatical(run, gh, tty, count, word):
    names = ["o/a", "o/b"][:count]
    for i, name in enumerate(names, 1):
        gh.get(name, id=i)
    result = run("apply", *names, input="n\n")
    assert word in result.stderr
    assert gh.writes == []
