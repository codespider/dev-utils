"""Repository, remote and base discovery."""

from conftest import git


def test_valid_repository_at_root(run_cli, repo, monkeypatch):
    monkeypatch.setenv("HOME", str(repo.path.parent.parent))
    result = run_cli(repo.path)
    assert result.exit_code == 0
    assert result.output.splitlines()[0] == "Repository: ~/r1/work"


def test_nested_directory_reports_toplevel(run_cli, repo):
    nested = repo.path / "a" / "b"
    nested.mkdir(parents=True)
    repo.merged_gone("feature/login")
    result = run_cli(nested)
    assert result.exit_code == 0
    first = result.output.splitlines()[0]
    assert first.endswith("/work")
    assert "feature/login" in result.output


def test_not_a_git_repository(run_cli, tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    result = run_cli(plain)
    assert result.exit_code == 1
    assert "No Git working tree found" in result.output
    assert "Traceback" not in result.output


def test_bare_repository_rejected(run_cli, repo):
    result = run_cli(repo.remote)
    assert result.exit_code == 1
    assert "non-bare Git working tree is required" in result.output


def test_inside_dot_git_rejected(run_cli, repo):
    result = run_cli(repo.path / ".git")
    assert result.exit_code == 1
    assert "non-bare Git working tree is required" in result.output


def test_empty_repository(run_cli, tmp_path):
    git(tmp_path, "init", "-q", "-b", "main", "empty")
    result = run_cli(tmp_path / "empty")
    assert result.exit_code == 0
    assert "Current branch: main (no commits yet)" in result.output
    assert "Summary: 0 candidates, 0 skipped" in result.output


def test_detached_head(run_cli, repo):
    repo.merged_gone("feature/login")
    repo.git("switch", "-q", "--detach", "main")
    result = run_cli(repo.path)
    assert result.exit_code == 0
    assert "Current branch: (detached HEAD)" in result.output
    assert "feature/login" in result.output
    assert "main" in result.output


def test_git_missing_is_reported_without_traceback(run_cli, repo, monkeypatch):
    monkeypatch.setenv("PATH", "")
    result = run_cli(repo.path)
    assert result.exit_code == 1
    assert "Git could not be found" in result.output
    assert "Traceback" not in result.output


# ---- remotes -----------------------------------------------------------------


def test_single_remote_with_non_standard_name(run_cli, make_repo):
    repo = make_repo(remote_name="upstream")
    result = run_cli(repo.path)
    assert result.exit_code == 0
    assert "Remote: upstream" in result.output
    assert "Base: upstream/main (not verified against remote)" in result.output


def test_multiple_remotes_require_choice_and_do_not_mutate(run_cli, repo, tmp_path):
    fork = tmp_path / "fork.git"
    git(tmp_path, "init", "-q", "--bare", "fork.git")
    repo.git("remote", "add", "fork", str(fork))
    repo.merged_gone("feature/login")
    before = repo.refs()
    for args in ((), ("--apply",), ("--refresh",)):
        result = run_cli(repo.path, *args)
        assert result.exit_code == 2
        assert "several remotes" in result.output
        assert "fork" in result.output and "origin" in result.output
    assert repo.refs() == before


def test_unknown_remote(run_cli, repo):
    result = run_cli(repo.path, "--remote", "nope")
    assert result.exit_code == 2
    assert "Remote 'nope' does not exist" in result.output
    assert "origin" in result.output


def test_repository_without_remotes(run_cli, make_repo):
    repo = make_repo(with_remote=False)
    repo.local_only("experiment")
    result = run_cli(repo.path)
    assert result.exit_code == 0
    assert "Remote: (none)" in result.output
    assert "No remote is configured" in result.output
    assert "Summary: 0 candidates, 2 skipped" in result.output


def test_repository_without_remotes_cannot_apply(run_cli, make_repo):
    repo = make_repo(with_remote=False)
    result = run_cli(repo.path, "--apply")
    assert result.exit_code == 1
    assert "no remote is configured" in result.output


# ---- base ----------------------------------------------------------------------


def test_default_base_from_remote_head_non_standard(run_cli, make_repo):
    repo = make_repo(default="trunk")
    result = run_cli(repo.path)
    assert "Base: origin/trunk (not verified against remote)" in result.output


def test_missing_remote_head_is_not_guessed(run_cli, repo):
    repo.git("remote", "set-head", "origin", "--delete")
    result = run_cli(repo.path)
    assert result.exit_code == 0
    assert "Base: undetermined" in result.output
    assert "use --base REF, or --refresh" in result.output
    assert "origin/main (" not in result.output


def test_explicit_base(run_cli, repo):
    repo.active("release")
    result = run_cli(repo.path, "--base", "origin/release")
    assert result.exit_code == 0
    assert "Base: origin/release (remote-tracking ref)" in result.output


def test_explicit_local_base_is_noted(run_cli, repo):
    result = run_cli(repo.path, "--base", "main")
    assert "Base: main (local branch; not updated by refresh)" in result.output


def test_nonexistent_base(run_cli, repo):
    result = run_cli(repo.path, "--base", "nope")
    assert result.exit_code == 2
    assert "not a local branch or remote-tracking ref" in result.output


def test_raw_commit_id_base_rejected(run_cli, repo):
    result = run_cli(repo.path, "--base", repo.oid("HEAD"))
    assert result.exit_code == 2


def test_base_ambiguous_with_tag(run_cli, repo):
    repo.local_only("stable")
    repo.git("tag", "stable", "main")
    result = run_cli(repo.path, "--base", "stable")
    assert result.exit_code == 2
    assert "ambiguous" in result.output


def test_base_ambiguous_between_branch_and_remote_ref(run_cli, repo):
    repo.git("branch", "origin/main", "main")
    result = run_cli(repo.path, "--base", "origin/main")
    assert result.exit_code == 2
    assert "ambiguous" in result.output


def test_invalid_base_fails_before_any_fetch(run_cli, repo, monkeypatch):
    from git_branch_cleanup import core

    called = []
    monkeypatch.setattr(core, "fetch_remote", lambda *a: called.append(1))
    result = run_cli(repo.path, "--apply", "--base", "nope")
    assert result.exit_code == 2
    assert called == []
