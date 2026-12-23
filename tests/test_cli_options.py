import subprocess
import sys

from git_branch_cleanup import core


def test_help_describes_all_options_and_read_only_default(run_cli, tmp_path):
    result = run_cli(tmp_path, "--help")
    assert result.exit_code == 0
    for opt in ("--dry-run", "--refresh", "--apply", "--base", "--remote", "--protect"):
        assert opt in result.output
    assert "read-only preview" in result.output
    assert "Nothing changes unless --refresh or --apply" in result.output


def test_dry_run_with_apply_is_rejected_without_git_calls(run_cli, repo, monkeypatch):
    calls = []
    monkeypatch.setattr(core, "fetch_remote", lambda *a: calls.append("fetch"))
    monkeypatch.setattr(core, "delete_branch", lambda *a: calls.append("delete"))
    before = repo.refs()
    result = run_cli(repo.path, "--dry-run", "--apply")
    assert result.exit_code == 2
    assert "--dry-run cannot be combined with --apply" in result.output
    assert calls == []
    assert repo.refs() == before


def test_force_option_does_not_exist(run_cli, repo):
    result = run_cli(repo.path, "--apply", "--force")
    assert result.exit_code == 2
    assert "No such option" in result.output


def test_dry_run_with_refresh_refreshes_but_never_deletes(run_cli, repo):
    repo.merged_gone("feature/login")
    result = run_cli(repo.path, "--dry-run", "--refresh")
    assert result.exit_code == 0
    assert "'origin' was refreshed in this run" in result.output
    assert "feature/login" in repo.branches()


def test_refresh_with_apply_equals_apply(run_cli, repo):
    repo.merged_gone("feature/login")
    result = run_cli(repo.path, "--refresh", "--apply", input="n\n", interactive=True)
    assert result.exit_code == 0
    assert "Branches to delete:" in result.output
    assert "feature/login" in repo.branches()


def test_module_entry_point(repo):
    proc = subprocess.run(
        [sys.executable, "-m", "git_branch_cleanup", "--help"],
        cwd=repo.path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "git-branch-cleanup" in proc.stdout or "Usage:" in proc.stdout
