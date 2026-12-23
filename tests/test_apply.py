"""--apply: confirmation, revalidation, safe deletion and outcome reporting."""

import subprocess
import sys

import pytest
from helpers import rows, summary

from git_branch_cleanup import cli as cli_module
from git_branch_cleanup import core
from git_common import git as gitmod
from git_common.git import GitResult

# ---- confirmation (task 8.1) ----------------------------------------------------


@pytest.mark.parametrize("answer", ["n\n", "\n", "no\n"])
def test_declining_deletes_nothing_and_exits_zero(run_cli, repo, answer):
    repo.merged_gone("feature/login")
    result = run_cli(repo.path, "--apply", interactive=True, input=answer)
    assert result.exit_code == 0
    assert "Delete 1 branch(es)? [y/N]" in result.output
    assert "No branches deleted." in result.output
    assert "feature/login" in repo.branches()


def test_end_of_input_at_prompt_aborts_without_deleting(run_cli, repo):
    repo.merged_gone("feature/login")
    result = run_cli(repo.path, "--apply", interactive=True, input="")
    assert result.exit_code == 1
    assert "Aborted" in result.output
    assert "feature/login" in repo.branches()


def test_exact_deletion_list_is_shown(run_cli, repo):
    tip = repo.merged_gone("feature/login")
    result = run_cli(repo.path, "--apply", interactive=True, input="n\n")
    assert f"Branches to delete:\n  feature/login  {tip[:12]}" in result.output


def _module_run(repo, stdin, input_text=None):
    return subprocess.run(
        [sys.executable, "-m", "git_branch_cleanup", "--apply"],
        cwd=repo.path,
        stdin=stdin,
        input=input_text,
        capture_output=True,
        text=True,
        check=False,
    )


def test_non_interactive_stdin_devnull_refuses(repo):
    repo.merged_gone("feature/login")
    proc = _module_run(repo, subprocess.DEVNULL)
    assert proc.returncode == 1
    assert "feature/login" in proc.stdout
    assert "Interactive confirmation is required" in proc.stderr
    assert "feature/login" in repo.branches()


def test_non_interactive_piped_yes_refuses(repo):
    repo.merged_gone("feature/login")
    proc = _module_run(repo, None, "y\n")
    assert proc.returncode == 1
    assert "Interactive confirmation is required" in proc.stderr
    assert "feature/login" in repo.branches()


def test_nothing_to_delete_does_not_prompt(run_cli, repo, monkeypatch):
    repo.unmerged_gone("feature/payment")
    prompts: list[str] = []

    def confirm(prompt: str) -> bool:
        prompts.append(prompt)
        return True

    monkeypatch.setattr(cli_module, "_confirm", confirm)
    result = run_cli(repo.path, "--apply", interactive=True)
    assert result.exit_code == 0
    assert "Nothing to delete." in result.output
    assert prompts == []


def test_failed_fetch_prevents_prompt_and_deletion(
    run_cli, repo, tmp_path, monkeypatch
):
    repo.merged_gone("feature/login")
    repo.git("update-ref", "-d", "refs/remotes/origin/feature/login")
    repo.git("remote", "set-url", "origin", str(tmp_path / "missing.git"))
    prompts: list[str] = []

    def confirm(prompt: str) -> bool:
        prompts.append(prompt)
        return True

    monkeypatch.setattr(cli_module, "_confirm", confirm)
    result = run_cli(repo.path, "--apply", interactive=True)
    assert result.exit_code == 1
    assert prompts == []
    assert "feature/login" in repo.branches()


# ---- revalidation (task 8.2) ----------------------------------------------------


def _new_commit_on(repo, rev):
    tree = repo.oid(f"{rev}^{{tree}}")
    return repo.git("commit-tree", "-p", rev, "-m", "concurrent", tree).strip()


def _apply_with_hook(run_cli, repo, monkeypatch, hook):
    def confirm(prompt):
        hook()
        return True

    monkeypatch.setattr(cli_module, "_confirm", confirm)
    return run_cli(repo.path, "--apply", interactive=True)


CHANGES = {
    "tip": (
        lambda r: r.git(
            "update-ref", "refs/heads/feature/login", _new_commit_on(r, "feature/login")
        ),
        "Branch tip changed since confirmation",
    ),
    "head": (lambda r: r.commit("moves HEAD"), "HEAD changed since confirmation"),
    "base": (
        lambda r: r.git(
            "update-ref", "refs/remotes/origin/main", _new_commit_on(r, "origin/main")
        ),
        "Base changed since confirmation",
    ),
    "upstream-config": (
        lambda r: r.git("config", "branch.feature/login.merge", "refs/heads/other"),
        "Upstream configuration changed since confirmation",
    ),
    "upstream-recreated": (
        lambda r: r.git("update-ref", "refs/remotes/origin/feature/login", "main"),
        "No longer eligible: Active upstream",
    ),
}


@pytest.mark.parametrize("change", sorted(CHANGES))
def test_state_change_after_confirmation_skips_branch(
    run_cli, repo, monkeypatch, change
):
    repo.merged_gone("feature/login")
    mutate, reason = CHANGES[change]
    result = _apply_with_hook(run_cli, repo, monkeypatch, lambda: mutate(repo))
    assert result.exit_code == 1
    assert rows(result.output)["feature/login"] == ("Skipped", reason)
    assert "feature/login" in repo.branches()
    assert summary(result.output) == "Summary: 0 deleted, 1 skipped, 0 failed"


def test_head_change_skips_every_remaining_branch(run_cli, repo, monkeypatch):
    repo.merged_gone("feature/a")
    repo.merged_gone("feature/b")
    result = _apply_with_hook(run_cli, repo, monkeypatch, lambda: repo.commit("x"))
    assert result.exit_code == 1
    got = rows(result.output)
    assert got["feature/a"] == ("Skipped", "HEAD changed since confirmation")
    assert got["feature/b"] == ("Skipped", "HEAD changed since confirmation")
    assert {"feature/a", "feature/b"} <= repo.branches()


def test_checked_out_after_confirmation_is_skipped(
    run_cli, repo, monkeypatch, tmp_path
):
    repo.merged_gone("feature/login")
    wt = tmp_path / "late-wt"
    result = _apply_with_hook(
        run_cli,
        repo,
        monkeypatch,
        lambda: repo.git("worktree", "add", "-q", str(wt), "feature/login"),
    )
    assert result.exit_code == 1
    section, text = rows(result.output)["feature/login"]
    assert section == "Skipped"
    assert text.startswith("No longer eligible: Checked out in another worktree")
    assert "feature/login" in repo.branches()


# ---- deletion and outcome (task 8.3) --------------------------------------------


def test_successful_apply(run_cli, repo):
    a = repo.merged_gone("feature/login")
    b = repo.merged_gone("fix/session")
    repo.local_only("local-experiment")
    result = run_cli(repo.path, "--apply", interactive=True, input="y\n")
    assert result.exit_code == 0, result.output
    got = rows(result.output)
    assert got["feature/login"] == ("Deleted", f"was {a[:12]}")
    assert got["fix/session"] == ("Deleted", f"was {b[:12]}")
    assert summary(result.output) == "Summary: 2 deleted, 0 skipped, 0 failed"
    assert repo.branches() == {"main", "local-experiment"}
    # Git removed the deleted branches' configuration; nothing else changed.
    assert "branch.feature/login" not in repo.git("config", "--local", "--list")


def test_git_refusal_is_reported_and_other_branches_continue(
    run_cli, repo, monkeypatch
):
    repo.merged_gone("feature/a")
    repo.merged_gone("feature/b")
    real = core.delete_branch

    def refuse_a(r, name):
        if name == "feature/a":
            return GitResult(("branch", "-d", name), 1, "", "error: simulated refusal")
        return real(r, name)

    monkeypatch.setattr(core, "delete_branch", refuse_a)
    result = run_cli(repo.path, "--apply", interactive=True, input="y\n")
    assert result.exit_code == 1
    got = rows(result.output)
    assert got["feature/a"] == ("Failed", "Git refused: error: simulated refusal")
    assert got["feature/b"][0] == "Deleted"
    assert summary(result.output) == "Summary: 1 deleted, 0 skipped, 1 failed"
    assert "feature/a" in repo.branches() and "feature/b" not in repo.branches()


def test_real_git_refusal_is_respected(run_cli, repo, monkeypatch):
    """Revalidation passes, but Git's own -d check refuses (simulated race)."""
    repo.merged_gone("feature/login")
    monkeypatch.setattr(core, "revalidate", lambda *a: None)

    def confirm(prompt):
        repo.git(
            "update-ref",
            "refs/heads/feature/login",
            _new_commit_on(repo, "feature/login"),
        )
        return True

    monkeypatch.setattr(cli_module, "_confirm", confirm)
    result = run_cli(repo.path, "--apply", interactive=True)
    assert result.exit_code == 1
    assert rows(result.output)["feature/login"][0] == "Failed"
    assert "feature/login" in repo.branches()


def test_shell_metacharacters_in_branch_name(run_cli, repo):
    repo.merged_gone("x;touch-pwned")
    result = run_cli(repo.path, "--apply", interactive=True, input="y\n")
    assert result.exit_code == 0, result.output
    assert "x;touch-pwned" not in repo.branches()
    for parent in (repo.path, repo.path.parent):
        assert not (parent / "touch-pwned").exists()
        assert not (parent / "pwned").exists()


def test_remote_branches_and_tags_are_preserved(run_cli, repo):
    repo.merged_gone("feature/login")
    repo.active("feature/search")
    repo.git("tag", "v1")
    repo.git("push", "-q", "origin", "v1")
    repo.git("tag", "local-only-tag")
    remote_before = repo.remote_git("for-each-ref", "--format=%(refname) %(objectname)")
    tags_before = repo.git("for-each-ref", "refs/tags/")
    result = run_cli(repo.path, "--apply", interactive=True, input="y\n")
    assert result.exit_code == 0
    assert repo.remote_git("for-each-ref", "--format=%(refname) %(objectname)") == (
        remote_before
    )
    assert repo.git("for-each-ref", "refs/tags/") == tags_before


def test_keyboard_interrupt_prints_partial_summary(run_cli, repo, monkeypatch):
    repo.merged_gone("feature/a")
    repo.merged_gone("feature/b")
    real = core.delete_branch

    def interrupt_on_b(r, name):
        if name == "feature/b":
            raise KeyboardInterrupt
        return real(r, name)

    monkeypatch.setattr(core, "delete_branch", interrupt_on_b)
    result = run_cli(repo.path, "--apply", interactive=True, input="y\n")
    assert result.exit_code == 130
    assert "Interrupted; remaining branches were not processed:\n  feature/b" in (
        result.output
    )
    assert rows(result.output)["feature/a"][0] == "Deleted"
    assert "feature/b" in repo.branches()


# ---- Git subcommand allow-list (task 8.4) ---------------------------------------

ALLOWED = {
    "version",
    "rev-parse",
    "symbolic-ref",
    "for-each-ref",
    "config",
    "remote",
    "worktree",
    "merge-base",
    "fetch",
    "ls-remote",
    "branch",
}
FORBIDDEN_TOKENS = {
    "-D",
    "--force",
    "-f",
    "push",
    "tag",
    "reset",
    "clean",
    "checkout",
    "switch",
    "stash",
    "update-ref",
    "gc",
    "set-head",
    "--add",
    "--unset",
    "--unset-all",
    "--replace-all",
    "--remove-section",
}


def test_only_allowed_git_commands_are_run(run_cli, repo, monkeypatch, tmp_path):
    repo.merged_gone("feature/login")
    repo.unmerged_gone("feature/payment")
    repo.git("worktree", "add", "-q", str(tmp_path / "wt"), "-b", "wt-branch")
    calls = []
    real = subprocess.run

    def record(argv, *args, **kwargs):
        calls.append(list(argv))
        return real(argv, *args, **kwargs)

    monkeypatch.setattr(gitmod.subprocess, "run", record)
    result = run_cli(
        repo.path, "--apply", "--protect", "x*", interactive=True, input="y\n"
    )
    assert result.exit_code == 0, result.output
    assert calls
    for argv in calls:
        assert argv[0] == "git"
        rest = argv[1:]
        while rest and rest[0] == "-c":
            assert rest[1].endswith(".followRemoteHEAD=never")
            rest = rest[2:]
        sub = rest[0]
        assert sub in ALLOWED, argv
        assert not FORBIDDEN_TOKENS & set(rest), argv
        if sub == "branch":
            assert rest[:3] == ["branch", "-d", "--end-of-options"], argv
        if sub == "config":
            assert {"--get", "--get-all", "--get-regexp"} & set(rest), argv
        if sub == "remote":
            assert rest == ["remote"], argv
        if sub == "worktree":
            assert rest[:2] == ["worktree", "list"], argv
    deletes = [a for a in calls if "branch" in a]
    assert [a[-1] for a in deletes] == ["feature/login"]


def test_git_error_during_revalidation_skips_and_keeps_summary(
    run_cli, repo, monkeypatch
):
    repo.merged_gone("feature/a")
    repo.merged_gone("feature/b")
    real = core.revalidate

    def flaky(confirmed, current, name):
        if name == "feature/b":
            raise gitmod.GitFailure("simulated failure")
        return real(confirmed, current, name)

    monkeypatch.setattr(core, "revalidate", flaky)
    result = run_cli(repo.path, "--apply", interactive=True, input="y\n")
    assert result.exit_code == 1
    got = rows(result.output)
    assert got["feature/a"][0] == "Deleted"
    assert got["feature/b"] == ("Skipped", "Revalidation failed: simulated failure")
    assert "feature/b" in repo.branches()
