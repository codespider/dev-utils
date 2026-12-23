"""`repo clone` against disposable local remotes (URLs rewritten via insteadOf)."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import git
from organizer_support import bare_remote, init_repo

from git_common import git as gitmod
from repo_organizer import clone as clone_mod

HOST = "git.example.test"


@pytest.fixture
def remote(tmp_path):
    """A local bare remote reachable as https://git.example.test/team/proj.git."""
    path = bare_remote(tmp_path / "remotes" / "team" / "proj.git")
    base = tmp_path / "remotes"
    key = f"url.{base}/.insteadOf"
    git(tmp_path, "config", "--global", "--add", key, f"https://{HOST}/")
    git(tmp_path, "config", "--global", "--add", key, f"git@{HOST}:")
    return path


@pytest.fixture
def git_calls(monkeypatch):
    calls: list[list[str]] = []
    real = subprocess.run

    def record(argv, *a, **k):
        if argv and argv[0] == "git":
            calls.append(list(argv))
        return real(argv, *a, **k)

    monkeypatch.setattr(gitmod.subprocess, "run", record)
    return calls


def _no_staging(root: Path) -> bool:
    return not any(p.name.startswith(".repo-clone-") for p in root.rglob(".repo-*"))


URL = f"https://{HOST}/team/proj.git"


def test_default_and_flat_layout(code_root, remote, run_repo):
    result = run_repo("--root", str(code_root), "clone", URL)
    assert result.exit_code == 0, result.stderr
    assert result.stdout == f"{code_root / 'proj'}\n"
    assert git(code_root / "proj", "rev-parse", "HEAD").strip()
    assert run_repo("--root", str(code_root), "ls").stdout == result.stdout
    flat = run_repo("--root", str(code_root / "x"), "ls")
    assert flat.exit_code == 2  # unrelated root does not exist; nothing created
    assert not (code_root / "x").exists()


def test_auto_and_explicit_flat(code_root, remote, run_repo):
    a = run_repo(
        "--root",
        str(code_root),
        "--layout",
        "auto",
        "clone",
        f"git@{HOST}:team/proj.git",
    )
    assert a.stdout.strip() == str(code_root / "proj")
    other = code_root / "second"
    other.mkdir()
    b = run_repo(
        "--root", str(other), "--layout", "flat", "clone", URL.removesuffix(".git")
    )
    assert b.exit_code == 0, b.stderr
    assert b.stdout.strip() == str(other / "proj")


def test_hierarchical_layout_and_listing(code_root, remote, run_repo):
    result = run_repo(
        "--root", str(code_root), "--layout", "hierarchical", "clone", URL
    )
    assert result.exit_code == 0, result.stderr
    dest = code_root / HOST / "team" / "proj"
    assert result.stdout == f"{dest}\n"
    for layout in ("auto", "hierarchical"):
        listing = run_repo("--root", str(code_root), "--layout", layout, "ls")
        assert listing.stdout == f"{dest}\n"


def test_hierarchical_requires_namespace(code_root, remote, run_repo, git_calls):
    result = run_repo(
        "--root",
        str(code_root),
        "--layout",
        "hierarchical",
        "clone",
        f"git@{HOST}:proj.git",
    )
    assert result.exit_code == 2
    assert "--layout flat" in result.stderr
    assert git_calls == [] and list(code_root.iterdir()) == []


def test_flat_collision(code_root, remote, run_repo, git_calls):
    existing = init_repo(code_root / "proj")
    (existing / "work.txt").write_text("uncommitted")
    head = git(existing, "rev-parse", "HEAD")
    git_calls.clear()
    result = run_repo(
        "--root", str(code_root), "clone", "https://github.com/other/proj.git"
    )
    assert result.exit_code == 1
    assert str(existing) in result.stderr and "--layout hierarchical" in result.stderr
    assert git_calls == []
    assert (existing / "work.txt").read_text() == "uncommitted"
    assert git(existing, "rev-parse", "HEAD") == head
    assert sorted(p.name for p in code_root.iterdir()) == ["proj"]


@pytest.mark.parametrize("kind", ["empty-dir", "file", "dangling-link"])
def test_existing_destination_untouched(kind, code_root, remote, run_repo, git_calls):
    dest = code_root / "proj"
    if kind == "empty-dir":
        dest.mkdir()
    elif kind == "file":
        dest.write_text("keep")
    else:
        dest.symlink_to(code_root / "missing")
    before = os.lstat(dest)
    result = run_repo("--root", str(code_root), "clone", URL)
    assert result.exit_code == 1
    assert git_calls == []
    after = os.lstat(dest)
    assert (before.st_ino, before.st_mode) == (after.st_ino, after.st_mode)


def test_missing_root_not_created(tmp_path, remote, run_repo, git_calls):
    root = tmp_path / "nope"
    result = run_repo("--root", str(root), "clone", URL)
    assert result.exit_code == 2
    assert not root.exists() and git_calls == []


def test_symlink_component_inside_root_allowed(code_root, remote, run_repo):
    real = code_root / "hosts" / HOST
    real.mkdir(parents=True)
    (code_root / HOST).symlink_to(real)
    result = run_repo(
        "--root", str(code_root), "--layout", "hierarchical", "clone", URL
    )
    assert result.exit_code == 0, result.stderr
    assert (real / "team" / "proj" / ".git").is_dir()


def test_symlink_escaping_root(code_root, tmp_path, remote, run_repo, git_calls):
    outside = tmp_path / "outside"
    outside.mkdir()
    (code_root / HOST).symlink_to(outside)
    result = run_repo(
        "--root", str(code_root), "--layout", "hierarchical", "clone", URL
    )
    assert result.exit_code == 1
    assert "outside the repository root" in result.stderr
    assert list(outside.iterdir()) == [] and git_calls == []


def test_parent_is_working_tree(code_root, remote, run_repo):
    init_repo(code_root / HOST)
    result = run_repo(
        "--root", str(code_root), "--layout", "hierarchical", "clone", URL
    )
    assert result.exit_code == 1
    assert "working tree" in result.stderr
    assert not (code_root / HOST / "team").exists()


def test_file_in_path(code_root, remote, run_repo):
    (code_root / HOST).write_text("x")
    result = run_repo(
        "--root", str(code_root), "--layout", "hierarchical", "clone", URL
    )
    assert result.exit_code == 1 and "not a directory" in result.stderr


def test_command_substitution_with_spaces(tmp_path, remote, run_repo_proc):
    root = tmp_path / "my code"
    root.mkdir()
    script = f'cd "$(python -m repo_organizer --root "{root}" clone {URL})" && pwd'
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
    bin_dir = tmp_path / "pybin"
    bin_dir.mkdir()
    wrapper = bin_dir / "python"
    wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    wrapper.chmod(0o755)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    proc = subprocess.run(
        ["bash", "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == str(root / "proj")


def test_shell_metacharacters_inert(code_root, tmp_path, run_repo):
    name = "proj$(touch pwned)"
    weird = bare_remote(tmp_path / "remotes" / "team" / f"{name}.git")
    git(
        tmp_path,
        "config",
        "--global",
        f"url.{tmp_path / 'remotes'}/.insteadOf",
        f"https://{HOST}/",
    )
    result = run_repo(
        "--root", str(code_root), "clone", f"https://{HOST}/team/{name}.git"
    )
    assert result.exit_code == 0, result.stderr
    assert (code_root / name / ".git").is_dir()
    assert not list(tmp_path.rglob("pwned"))
    assert weird.exists()


def test_submodules_not_initialised(code_root, tmp_path, remote, run_repo):
    sub = bare_remote(tmp_path / "remotes" / "team" / "sub.git")
    work = tmp_path / "work"
    git(tmp_path, "clone", "-q", str(remote), "work")
    git(
        work,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        "-q",
        str(sub),
        "sub",
    )
    git(work, "commit", "-q", "-m", "add submodule")
    git(work, "push", "-q", "origin", "main")
    git(tmp_path, "config", "--global", "submodule.recurse", "true")
    git(tmp_path, "config", "--global", "protocol.file.allow", "always")
    result = run_repo("--root", str(code_root), "clone", URL)
    assert result.exit_code == 0, result.stderr
    sub_dir = code_root / "proj" / "sub"
    assert sub_dir.is_dir() and list(sub_dir.iterdir()) == []


def test_no_credential_config(code_root, tmp_path, remote, run_repo):
    global_cfg = Path(os.environ["GIT_CONFIG_GLOBAL"]).read_text()
    result = run_repo("--root", str(code_root), "clone", URL)
    assert result.exit_code == 0
    local = git(code_root / "proj", "config", "--local", "--list")
    assert "credential." not in local
    assert Path(os.environ["GIT_CONFIG_GLOBAL"]).read_text() == global_cfg


def test_unreachable_remote_cleans_up(code_root, remote, run_repo):
    url = f"https://{HOST}/team/missing.git"
    result = run_repo(
        "--root", str(code_root), "--layout", "hierarchical", "clone", url
    )
    assert result.exit_code == 1
    assert "git clone failed" in result.stderr
    assert not (code_root / HOST).exists()
    assert list(code_root.iterdir()) == []


def test_preexisting_parent_preserved(code_root, remote, run_repo):
    team = code_root / HOST / "team"
    team.mkdir(parents=True)
    (team / "keep.txt").write_text("keep")
    result = run_repo(
        "--root",
        str(code_root),
        "--layout",
        "hierarchical",
        "clone",
        f"https://{HOST}/team/missing.git",
    )
    assert result.exit_code == 1
    assert sorted(p.name for p in team.iterdir()) == ["keep.txt"]


def test_destination_created_concurrently(code_root, remote, run_repo, monkeypatch):
    real = clone_mod._create_parents

    def racing(root, parts):
        created = real(root, parts)
        (code_root / "proj").mkdir()  # someone else creates it right now
        return created

    monkeypatch.setattr(clone_mod, "_create_parents", racing)
    result = run_repo("--root", str(code_root), "clone", URL)
    assert result.exit_code == 1
    assert "appeared" in result.stderr
    assert list((code_root / "proj").iterdir()) == []
    assert _no_staging(code_root)


def test_reservation_filled_during_clone(code_root, remote, run_repo, monkeypatch):
    real = clone_mod._git_clone

    def intruder(parent, url, target):
        real(parent, url, target)
        (code_root / "proj" / "intruder.txt").write_text("mine")

    monkeypatch.setattr(clone_mod, "_git_clone", intruder)
    result = run_repo("--root", str(code_root), "clone", URL)
    assert result.exit_code == 1
    assert "changed while cloning" in result.stderr
    assert sorted(p.name for p in (code_root / "proj").iterdir()) == ["intruder.txt"]
    assert _no_staging(code_root)


@pytest.fixture
def ssh_stub(tmp_path: Path) -> Callable[[str], Path]:
    def make(body: str) -> Path:
        stub = tmp_path / "ssh-stub"
        stub.write_text(f"#!/bin/sh\n{body}\n")
        stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
        git(tmp_path, "config", "--global", "core.sshCommand", str(stub))
        return stub

    return make


def test_clone_timeout(code_root, run_repo, monkeypatch, ssh_stub):
    ssh_stub("sleep 30")
    monkeypatch.setattr(clone_mod, "CLONE_TIMEOUT", 1.0)
    result = run_repo(
        "--root", str(code_root), "clone", "ssh://git@hang.example/team/proj.git"
    )
    assert result.exit_code == 1
    assert "timed out" in result.stderr
    assert list(code_root.iterdir()) == []


def test_interrupt_cleans_up(code_root, remote, run_repo, monkeypatch):
    def interrupted(parent, url, target):
        target.mkdir()
        (target / "partial").write_text("x")
        raise KeyboardInterrupt

    monkeypatch.setattr(clone_mod, "_git_clone", interrupted)
    result = run_repo(
        "--root", str(code_root), "--layout", "hierarchical", "clone", URL
    )
    assert result.exit_code == 130
    assert list(code_root.iterdir()) == []


def test_username_masked(code_root, run_repo, ssh_stub):
    ssh_stub('echo "Permission denied (publickey)." >&2; exit 255')
    url = "https://codespider@auth.example.invalid/team/proj.git"
    result = run_repo("--root", str(code_root), "clone", url)
    assert result.exit_code == 1
    assert "codespider@" not in result.stderr
    assert "https://***@auth.example.invalid" in result.stderr


def test_clone_git_allow_list(code_root, remote, run_repo, git_calls):
    result = run_repo("--root", str(code_root), "clone", URL)
    assert result.exit_code == 0, result.stderr
    subcommands = []
    for argv in git_calls:
        args = argv[1:]
        while args and args[0] == "-c":
            args = args[2:]
        subcommands.append(args[0])
        if args[0] == "clone":
            assert args.index("--end-of-options") == args.index(URL) - 1
    assert set(subcommands) <= {"version", "rev-parse", "clone"}
    assert "clone" in subcommands


def test_unsupported_scheme_message_is_readable(code_root, run_repo):
    result = run_repo("--root", str(code_root), "clone", "http://example.com/a/b.git")
    assert result.exit_code == 2
    assert "'http' scheme is not supported" in result.stderr
    assert "ssh://host[:port]/namespace/name[.git]" in result.stderr
    assert "***" not in result.stderr
