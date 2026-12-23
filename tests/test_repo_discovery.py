"""Filesystem discovery and the `repo ls` output contract."""

from __future__ import annotations

import os
import subprocess

import pytest
from conftest import git
from organizer_support import init_repo, snapshot

from repo_organizer import discovery
from repo_organizer.discovery import MAX_DEPTH, Kind, classify, discover


def rels(root, layout="auto"):
    return [r.rel for r in discover(root, layout).repositories]


@pytest.fixture
def mixed(code_root):
    init_repo(code_root / "dev-utils")
    init_repo(code_root / "github.com" / "codespider" / "scripts")
    init_repo(code_root / "gitlab.com" / "group" / "sub" / "project")
    return code_root


def test_layouts(mixed):
    assert rels(mixed) == [
        "dev-utils",
        "github.com/codespider/scripts",
        "gitlab.com/group/sub/project",
    ]
    assert rels(mixed, "flat") == ["dev-utils"]
    assert rels(mixed, "hierarchical") == [
        "github.com/codespider/scripts",
        "gitlab.com/group/sub/project",
    ]


def test_depth_bound(code_root):
    assert MAX_DEPTH == 5
    init_repo(code_root.joinpath("a", "b", "c", "d", "five"))
    init_repo(code_root.joinpath("a", "b", "c", "d", "e", "six"))
    assert rels(code_root) == ["a/b/c/d/five"]


def test_working_tree_kinds(code_root):
    main = init_repo(code_root / "main")
    git(main, "worktree", "add", "-q", "-b", "feature", str(code_root / "wt"))
    git(code_root, "init", "-q", "--bare", "mirror.git")
    (code_root / "notes.git").mkdir()
    broken = code_root / "broken"
    broken.mkdir()
    (broken / ".git").write_text("gitdir: /nonexistent/worktrees/x\n")
    garbage = code_root / "garbage"
    garbage.mkdir()
    (garbage / ".git").write_text("hello\n")
    assert classify(code_root / "wt")[0] is Kind.WORKTREE
    assert classify(code_root / "mirror.git")[0] is Kind.BARE
    found = discover(code_root)
    assert [r.rel for r in found.repositories] == ["main", "wt"]
    joined = "\n".join(found.warnings)
    assert "broken" in joined and "garbage" in joined


def test_no_descent_into_repos_or_pruned_dirs(code_root):
    outer = init_repo(code_root / "outer")
    init_repo(outer / "nested")
    sub_remote = init_repo(code_root.parent / "subsrc")
    git(
        outer,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        "-q",
        str(sub_remote),
        "sub",
    )
    scratch = code_root / "scratch"
    init_repo(scratch / "node_modules" / "pkg")
    init_repo(scratch / ".cache" / "x")
    init_repo(scratch / "__pycache__" / "y")
    venv = scratch / "venv-like"
    venv.mkdir()
    (venv / "pyvenv.cfg").write_text("home = /usr\n")
    init_repo(venv / "src" / "z")
    init_repo(code_root / ".repo-clone-abc123" / "staged")
    assert rels(code_root) == ["outer"]


def test_symlink_loop_and_alias(code_root):
    init_repo(code_root / "real")
    (code_root / "alias").symlink_to(code_root / "real")
    loop_dir = code_root / "dir"
    loop_dir.mkdir()
    (loop_dir / "back").symlink_to(code_root)
    assert rels(code_root) == ["real"]


def test_symlink_to_repository_outside_root(code_root, tmp_path):
    outside = init_repo(tmp_path / "elsewhere" / "ext")
    (code_root / "linked").symlink_to(outside)
    found = discover(code_root).repositories
    assert [r.rel for r in found] == ["linked"]
    assert found[0].path == code_root / "linked"


def test_unreadable_subdirectory(code_root, no_access, run_repo):
    init_repo(code_root / "ok")
    locked = code_root / "locked"
    locked.mkdir()
    no_access(locked)
    result = run_repo("--root", str(code_root), "ls")
    assert result.exit_code == 0
    assert result.stdout.splitlines() == [str(code_root / "ok")]
    assert str(locked) in result.stderr


def test_ordering_is_stable_and_case_insensitive(code_root):
    for name in ("beta", "alpha-2", "Alpha"):
        init_repo(code_root / name)
    init_repo(code_root / "github.com" / "x" / "zeta")
    expected = ["Alpha", "alpha-2", "beta", "github.com/x/zeta"]
    assert rels(code_root) == expected
    assert rels(code_root) == expected


def test_discovery_runs_no_process(mixed, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("discovery must not start processes")

    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(subprocess, "Popen", boom)
    assert len(rels(mixed)) == 3


# ---- repo ls ---------------------------------------------------------------


def test_bare_repo_equals_ls(mixed, run_repo, run_repo_proc, tmp_path):
    bare = run_repo("--root", str(mixed))
    ls = run_repo("--root", str(mixed), "ls")
    assert bare.exit_code == ls.exit_code == 0
    assert bare.stdout_bytes == ls.stdout_bytes
    p_bare = run_repo_proc("--root", str(mixed), cwd=tmp_path)
    p_ls = run_repo_proc("--root", str(mixed), "ls", cwd=tmp_path)
    assert p_bare.exit_code == p_ls.exit_code == 0, p_bare.stderr
    assert p_bare.stdout_bytes == p_ls.stdout_bytes == ls.stdout_bytes


def test_ls_output_contract(code_root, run_repo):
    init_repo(code_root / "my repo")
    init_repo(code_root / "dev-utils")
    result = run_repo("--root", str(code_root), "ls")
    assert result.stdout_bytes == (
        f"{code_root}/dev-utils\n{code_root}/my repo\n".encode()
    )
    assert b"\x1b" not in result.stdout_bytes


def test_ls_null(code_root, run_repo):
    init_repo(code_root / "a")
    init_repo(code_root / "b")
    for flag in ("--null", "-0"):
        result = run_repo("--root", str(code_root), "ls", flag)
        assert result.stdout_bytes == f"{code_root}/a\0{code_root}/b\0".encode()


def test_newline_in_path(code_root, run_repo):
    init_repo(code_root / "ok")
    init_repo(code_root / "bad\nname")
    plain = run_repo("--root", str(code_root), "ls")
    assert plain.stdout.splitlines() == [str(code_root / "ok")]
    assert "newline" in plain.stderr
    nul = run_repo("--root", str(code_root), "ls", "--null")
    assert nul.stdout_bytes.split(b"\0")[:2] == [
        os.fsencode(code_root / "bad\nname"),
        os.fsencode(code_root / "ok"),
    ]


def test_empty_root(code_root, run_repo):
    result = run_repo("--root", str(code_root), "ls")
    assert result.exit_code == 0
    assert result.stdout == ""
    assert "no repositories found" in result.stderr


def test_ls_without_git(mixed, monkeypatch, run_repo, tmp_path):
    empty = tmp_path / "emptybin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    result = run_repo("--root", str(mixed), "ls")
    assert result.exit_code == 0
    assert len(result.stdout.splitlines()) == 3


def test_ls_is_read_only(mixed, run_repo):
    dirty = mixed / "dev-utils"
    (dirty / "README").write_text("changed\n")
    before = snapshot(mixed)
    run_repo("--root", str(mixed), "ls")
    run_repo("--root", str(mixed))
    assert snapshot(mixed) == before


def test_max_depth_constant_used(monkeypatch, code_root):
    init_repo(code_root.joinpath("a", "b", "c"))
    monkeypatch.setattr(discovery, "MAX_DEPTH", 2)
    monkeypatch.setitem(discovery._DEPTHS, "auto", (1, 2))
    assert rels(code_root) == []
