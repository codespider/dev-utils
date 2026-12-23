"""Scoped refresh, remote default-branch verification and refresh failures."""

from conftest import git
from helpers import rows

from git_branch_cleanup import cli as cli_module


def test_refresh_never_prunes_tags(run_cli, repo):
    repo.git("tag", "v1")
    repo.git("push", "-q", "origin", "v1")
    repo.remote_git("tag", "-d", "v1")
    repo.git("config", "fetch.pruneTags", "true")
    repo.git("config", "remote.origin.pruneTags", "true")
    repo.git("config", "remote.origin.tagOpt", "--tags")
    result = run_cli(repo.path, "--refresh")
    assert result.exit_code == 0, result.output
    assert repo.git("tag", "--list").split() == ["v1"]


def test_refresh_does_not_fetch_new_tags(run_cli, repo):
    repo.remote_git("tag", "remote-only", "main")
    run_cli(repo.path, "--refresh")
    assert "remote-only" not in repo.git("tag", "--list")


def test_refresh_contacts_and_prunes_only_selected_remote(run_cli, repo, tmp_path):
    repo.git("remote", "add", "fork", str(tmp_path / "does-not-exist.git"))
    repo.git("update-ref", "refs/remotes/fork/old", "main")
    repo.merged_gone("feature/login")
    result = run_cli(repo.path, "--refresh", "--remote", "origin")
    assert result.exit_code == 0, result.output
    assert repo.oid("refs/remotes/fork/old")
    assert rows(result.output)["feature/login"][0] == "Candidates"


def test_refresh_prunes_deleted_remote_branches(run_cli, repo):
    repo.merged_gone("feature/login")
    assert "refs/remotes/origin/feature/login" in repo.refs()
    run_cli(repo.path, "--refresh")
    assert "refs/remotes/origin/feature/login" not in repo.refs()


def test_refresh_only_never_deletes_local_branches(run_cli, repo):
    repo.merged_gone("feature/login")
    result = run_cli(repo.path, "--refresh")
    assert result.exit_code == 0
    assert "feature/login" in repo.branches()


def _refused(run_cli, repo, *args):
    before = repo.refs()
    result = run_cli(repo.path, *args)
    assert result.exit_code == 1
    assert "Refusing to refresh" in result.output
    assert repo.refs() == before
    return result


def test_tag_refspec_refuses_refresh(run_cli, repo):
    repo.merged_gone("feature/login")
    repo.git("config", "--add", "remote.origin.fetch", "+refs/tags/*:refs/tags/*")
    result = _refused(run_cli, repo, "--apply")
    assert "writes outside refs/remotes/origin/" in result.output
    assert "feature/login" in repo.branches()


def test_mirror_remote_refuses_refresh(run_cli, repo):
    repo.git("config", "remote.origin.mirror", "true")
    assert "mirror" in _refused(run_cli, repo, "--refresh").output


def test_missing_fetch_refspec_refuses_refresh(run_cli, repo):
    repo.git("config", "--unset-all", "remote.origin.fetch")
    assert "no fetch refspec" in _refused(run_cli, repo, "--refresh").output


# ---- remote default branch (task 7.2) -------------------------------------------


def _switch_remote_default(repo, branch):
    repo.git("push", "-q", "origin", f"main:refs/heads/{branch}")
    repo.remote_git("symbolic-ref", "HEAD", f"refs/heads/{branch}")


def test_outdated_local_remote_head_disables_deletion(run_cli, repo):
    repo.merged_gone("feature/login")
    _switch_remote_default(repo, "trunk")
    before = repo.git("symbolic-ref", "refs/remotes/origin/HEAD")
    result = run_cli(repo.path, "--apply", interactive=True, input="y\n")
    assert result.exit_code == 1
    assert "points to origin/main but the remote's default branch is origin/trunk" in (
        result.output
    )
    assert "git remote set-head origin --auto" in result.output
    assert "No branches were deleted" in result.output
    assert "feature/login" in repo.branches()
    assert repo.git("symbolic-ref", "refs/remotes/origin/HEAD") == before


def test_outdated_local_remote_head_with_explicit_base(run_cli, repo):
    repo.merged_gone("feature/login")
    _switch_remote_default(repo, "trunk")
    result = run_cli(repo.path, "--refresh", "--base", "origin/main")
    assert result.exit_code == 0
    assert "Base: origin/main (remote-tracking ref)" in result.output
    assert rows(result.output)["feature/login"][0] == "Candidates"
    # The remote's verified default branch is protected even with --base.
    repo.git("branch", "trunk", "origin/trunk")
    repo.git("branch", "--set-upstream-to", "origin/trunk", "trunk")
    repo.remote_git("update-ref", "-d", "refs/heads/trunk")
    repo.remote_git("symbolic-ref", "HEAD", "refs/heads/main")
    _switch_remote_default(repo, "trunk")
    result = run_cli(repo.path, "--refresh", "--base", "origin/main")
    assert rows(result.output)["trunk"] == ("Skipped", "Default branch")


def test_missing_local_remote_head_uses_verified_branch(run_cli, repo):
    repo.merged_gone("feature/login")
    repo.git("remote", "set-head", "origin", "--delete")
    result = run_cli(repo.path, "--refresh")
    assert (
        "Base: origin/main (verified against remote; local origin/HEAD is not set)"
        in result.output
    )
    assert rows(result.output)["feature/login"][0] == "Candidates"
    # The refresh itself must not have recreated the symbolic ref.
    assert "refs/remotes/origin/HEAD" not in repo.refs()


def test_remote_without_head_requires_base(run_cli, repo):
    repo.merged_gone("feature/login")
    repo.remote_git("symbolic-ref", "HEAD", "refs/heads/unborn")
    result = run_cli(repo.path, "--apply", interactive=True, input="y\n")
    assert result.exit_code == 1
    assert "does not advertise a default branch; use --base REF" in result.output
    assert "feature/login" in repo.branches()


# ---- refresh status and failures (task 7.3) -------------------------------------


def test_unreachable_remote_fails_without_prompt_and_masks_credentials(
    run_cli, repo, monkeypatch
):
    repo.merged_gone("feature/login")
    repo.git("remote", "set-url", "origin", "https://alice:s3cret@127.0.0.1:9/repo.git")
    confirmations: list[str] = []

    def confirm(prompt: str) -> bool:
        confirmations.append(prompt)
        return True

    monkeypatch.setattr(cli_module, "_confirm", confirm)
    result = run_cli(repo.path, "--apply", interactive=True)
    assert result.exit_code == 1
    assert "remote refresh failed" in result.output
    assert "No branches were deleted" in result.output
    assert "s3cret" not in result.output and "alice" not in result.output
    assert confirmations == []
    assert "feature/login" in repo.branches()


def test_missing_local_remote_path_fails_refresh(run_cli, repo, tmp_path):
    repo.git("remote", "set-url", "origin", str(tmp_path / "nowhere.git"))
    result = run_cli(repo.path, "--refresh")
    assert result.exit_code == 1
    assert "remote refresh failed: git fetch failed" in result.output


def test_refresh_does_not_touch_unrelated_repositories(run_cli, repo, tmp_path):
    other = tmp_path / "unrelated"
    git(tmp_path, "init", "-q", "unrelated")
    before = sorted(p.name for p in (other / ".git").iterdir())
    run_cli(repo.path, "--refresh")
    assert sorted(p.name for p in (other / ".git").iterdir()) == before
