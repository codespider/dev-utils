"""Repository root resolution and validation (`repo --root`, REPO_HOME, ~/code)."""

from __future__ import annotations

import os

from organizer_support import RepoResult, init_repo


def _paths(result: RepoResult) -> list[str]:
    return result.stdout.splitlines()


def test_explicit_root_wins_over_env(tmp_path, monkeypatch, run_repo):
    a, b = tmp_path / "a", tmp_path / "b"
    init_repo(a / "in-a")
    init_repo(b / "in-b")
    monkeypatch.setenv("REPO_HOME", str(a))
    result = run_repo("--root", str(b), "ls")
    assert result.exit_code == 0
    assert _paths(result) == [str(b / "in-b")]


def test_env_used_without_option(tmp_path, monkeypatch, run_repo):
    a = tmp_path / "a"
    init_repo(a / "in-a")
    monkeypatch.setenv("REPO_HOME", str(a))
    assert _paths(run_repo("ls")) == [str(a / "in-a")]


def test_default_root_is_home_code(tmp_path, monkeypatch, run_repo):
    home = tmp_path / "home"  # HOME set by the isolated_git fixture
    init_repo(home / "code" / "proj")
    monkeypatch.delenv("REPO_HOME", raising=False)
    assert _paths(run_repo("ls")) == [str(home / "code" / "proj")]
    monkeypatch.setenv("REPO_HOME", "")  # empty counts as unset
    assert _paths(run_repo("ls")) == [str(home / "code" / "proj")]


def test_tilde_and_spaces_in_repo_home(tmp_path, monkeypatch, run_repo):
    home = tmp_path / "home"
    init_repo(home / "my code" / "proj")
    monkeypatch.setenv("REPO_HOME", "~/my code")
    result = run_repo("ls")
    assert result.exit_code == 0
    assert _paths(result) == [str(home / "my code" / "proj")]


def test_relative_root_and_unicode(tmp_path, monkeypatch, run_repo):
    work = tmp_path / "cwd"
    init_repo(work / "projects" / "café")
    monkeypatch.chdir(work)
    result = run_repo("--root", "projects", "ls")
    assert _paths(result) == [str(work / "projects" / "café")]


def test_root_read_at_invocation_time(tmp_path, monkeypatch, run_repo):
    a, b = tmp_path / "a", tmp_path / "b"
    init_repo(a / "x")
    init_repo(b / "y")
    monkeypatch.setenv("REPO_HOME", str(a))
    assert _paths(run_repo("ls")) == [str(a / "x")]
    monkeypatch.setenv("REPO_HOME", str(b))
    assert _paths(run_repo("ls")) == [str(b / "y")]


def test_missing_root_reported_and_not_created(tmp_path, run_repo):
    missing = tmp_path / "nonexistent" / "place"
    result = run_repo("--root", str(missing), "ls")
    assert result.exit_code == 2
    assert str(missing) in result.stderr and "--root" in result.stderr
    assert result.stdout == ""
    assert not missing.exists() and not missing.parent.exists()


def test_root_is_file(tmp_path, monkeypatch, run_repo):
    f = tmp_path / "file"
    f.write_text("x")
    monkeypatch.setenv("REPO_HOME", str(f))
    result = run_repo("ls")
    assert result.exit_code == 2
    assert "REPO_HOME" in result.stderr and "not a directory" in result.stderr


def test_unreadable_root(tmp_path, run_repo, no_access):
    root = tmp_path / "locked"
    root.mkdir()
    no_access(root)
    result = run_repo("--root", str(root), "ls")
    assert result.exit_code == 2
    assert "not readable" in result.stderr


def test_root_that_is_a_repository(tmp_path, run_repo):
    repo = init_repo(tmp_path / "checkout")
    for sub in ("ls", "status"):
        result = run_repo("--root", str(repo), sub)
        assert result.exit_code == 2
        assert "itself a Git working tree" in result.stderr
        assert result.stdout == ""


def test_empty_root_option_rejected(run_repo):
    assert run_repo("--root", "", "ls").exit_code == 2


def test_environment_not_modified(code_root, monkeypatch, run_repo):
    init_repo(code_root / "x")
    monkeypatch.setenv("REPO_HOME", str(code_root))
    before = dict(os.environ)
    run_repo("ls")
    run_repo("status")
    assert dict(os.environ) == before
