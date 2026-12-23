"""`repo` command identity, routing and exit statuses."""

from __future__ import annotations

import pytest
from conftest import guard
from organizer_support import init_repo

SUBCOMMANDS = ("ls", "status", "clone", "pull")


def test_fixture_paths_are_disposable(code_root, tmp_path):
    repo = init_repo(code_root / "x")
    assert guard(repo) == repo.resolve()
    with pytest.raises(RuntimeError):
        guard(tmp_path.parent.parent.parent / "elsewhere")


def test_help_lists_everything(run_repo, run_repo_proc, tmp_path):
    for result in (run_repo("--help"), run_repo_proc("--help", cwd=tmp_path)):
        assert result.exit_code == 0
        for word in (*SUBCOMMANDS, "--root", "--layout"):
            assert word in result.stdout
    assert "Usage: repo" in run_repo_proc("--help", cwd=tmp_path).stdout


@pytest.mark.parametrize("sub", SUBCOMMANDS)
def test_subcommand_help(sub, run_repo_proc, tmp_path):
    result = run_repo_proc(sub, "--help", cwd=tmp_path)
    assert result.exit_code == 0, result.stderr


def test_unknown_subcommand(run_repo):
    result = run_repo("frobnicate")
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "No such command" in result.stderr


def test_invalid_layout(run_repo):
    result = run_repo("--layout", "nested", "ls")
    assert result.exit_code == 2
    for name in ("auto", "flat", "hierarchical"):
        assert name in result.stderr


def test_interrupt_maps_to_130(code_root, monkeypatch, run_repo):
    from repo_organizer import cli

    def interrupted(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "discover", interrupted)
    result = run_repo("--root", str(code_root), "ls")
    assert result.exit_code == 130
    assert "Traceback" not in result.stderr
