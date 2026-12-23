import subprocess

import pytest

from git_branch_cleanup import git as gitmod
from git_branch_cleanup.git import (
    GitError,
    GitFailure,
    GitNotFound,
    GitTimeout,
    check_version,
    parse_version,
    redact,
    run_git,
)


def test_run_git_captures_output(repo):
    result = run_git(repo.path, "rev-parse", "--show-toplevel")
    assert result.returncode == 0
    assert result.stdout.strip() == str(repo.path.resolve())
    assert result.args == ("rev-parse", "--show-toplevel")


def test_run_git_nonzero_exit_reports_subcommand_and_stderr(repo):
    with pytest.raises(GitError) as info:
        run_git(repo.path, "rev-parse", "--verify", "refs/heads/does-not-exist")
    assert "git rev-parse failed (exit 128)" in str(info.value)
    assert info.value.result.returncode == 128


def test_run_git_accepts_listed_exit_codes(repo):
    result = run_git(
        repo.path, "symbolic-ref", "--quiet", "refs/heads/main", ok_codes=(0, 1)
    )
    assert result.returncode == 1


def test_missing_git_executable(repo, monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(GitNotFound):
        run_git(repo.path, "version")


def test_missing_directory_is_not_reported_as_missing_git(tmp_path):
    with pytest.raises(GitFailure) as info:
        run_git(tmp_path / "nope", "version")
    assert not isinstance(info.value, GitNotFound)


def test_timeout(repo, monkeypatch):
    def fake_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs["timeout"])

    monkeypatch.setattr(gitmod.subprocess, "run", fake_run)
    with pytest.raises(GitTimeout) as info:
        run_git(repo.path, "-c", "x.y=z", "fetch", "origin", timeout=5)
    assert "git fetch timed out after 5 seconds" in str(info.value)


def test_environment_disables_prompts_and_optional_locks(repo, monkeypatch):
    seen = {}
    real = subprocess.run

    def spy(*args, **kwargs):
        seen.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(gitmod.subprocess, "run", spy)
    run_git(repo.path, "version")
    assert seen["env"]["GIT_OPTIONAL_LOCKS"] == "0"
    assert seen["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert seen["stdin"] is subprocess.DEVNULL
    assert "shell" not in seen or seen["shell"] is False
    assert seen["cwd"] == repo.path


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "fatal: https://alice:s3cret@example.com/repo.git not found",
            "fatal: https://***@example.com/repo.git not found",
        ),
        ("https://ghp_token@github.com/x/y", "https://***@github.com/x/y"),
        ("ssh://git@host:22/repo", "ssh://***@host:22/repo"),
        ("no urls here", "no urls here"),
        ("https://example.com/path@v1", "https://example.com/path@v1"),
    ],
)
def test_redact(text, expected):
    assert redact(text) == expected
    assert "s3cret" not in redact(text)


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("git version 2.35.1\n", (2, 35)),
        ("git version 2.36.0\n", (2, 36)),
        ("git version 2.98.0\n", (2, 98)),
        ("git version 2.39.3 (Apple Git-146)\n", (2, 39)),
        ("something else", None),
    ],
)
def test_parse_version(output, expected):
    assert parse_version(output) == expected


def _fake_version(monkeypatch, text):
    def fake(repo, *args, **kwargs):
        return gitmod.GitResult(args, 0, text, "")

    monkeypatch.setattr(gitmod, "run_git", fake)


@pytest.mark.parametrize(
    "text", ["git version 2.36.0", "git version 2.39.3 (Apple Git-146)"]
)
def test_check_version_accepts_supported(tmp_path, monkeypatch, text):
    _fake_version(monkeypatch, text)
    assert check_version(tmp_path) >= (2, 36)


def test_check_version_rejects_old(tmp_path, monkeypatch):
    _fake_version(monkeypatch, "git version 2.35.1")
    with pytest.raises(GitFailure, match="2.36 or newer is required; found 2.35"):
        check_version(tmp_path)


def test_check_version_rejects_unparseable(tmp_path, monkeypatch):
    _fake_version(monkeypatch, "hg version 6")
    with pytest.raises(GitFailure, match="Could not determine"):
        check_version(tmp_path)
