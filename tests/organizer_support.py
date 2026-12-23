"""Fixtures and helpers for the ``repo`` organizer tests.

Registered from ``conftest.py`` via ``pytest_plugins``. Everything builds on
the Phase 1 isolation (``isolated_git``) and the ``guard`` path check, so no
test can touch a real repository, the user's Git configuration or ``~/code``.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
from click.testing import CliRunner
from conftest import CHECKOUT, git, guard

from repo_organizer import cli as repo_cli


def init_repo(path: Path, *, branch: str = "main", commit: bool = True) -> Path:
    """Create a standalone repository at ``path`` with one commit."""
    path = guard(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    git(path.parent, "init", "-q", "-b", branch, path.name)
    if commit:
        (path / "README").write_text(f"{path.name}\n")
        git(path, "add", "README")
        git(path, "commit", "-q", "-m", "initial")
    return path


def commit_file(repo: Path, name: str, content: str = "x\n", msg: str = "c") -> str:
    target = repo / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD").strip()


def bare_remote(path: Path, *, branch: str = "main") -> Path:
    """A bare remote with one commit on ``branch`` (pushed from a seed clone)."""
    path = guard(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    git(path.parent, "init", "-q", "--bare", "-b", branch, path.name)
    seed = init_repo(path.parent / f".seed-{path.name}", branch=branch)
    git(seed, "push", "-q", str(path), branch)
    return path


def clone(remote: Path, dest: Path, *args: str) -> Path:
    dest = guard(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    git(dest.parent, "clone", "-q", *args, str(remote), dest.name)
    return dest


def push_new_commit(remote: Path, branch: str = "main", name: str = "up.txt") -> str:
    """Add a commit to ``branch`` of a bare remote through a scratch clone."""
    scratch = guard(remote.parent / f".scratch-{remote.name}")
    if not scratch.exists():
        clone(remote, scratch)
    git(scratch, "fetch", "-q", "origin")
    git(scratch, "checkout", "-q", "-B", branch, f"origin/{branch}")
    n = len(list(scratch.glob(f"*-{name}"))) + 1
    oid = commit_file(scratch, f"{n}-{name}", f"{n}\n", f"upstream {n}")
    git(scratch, "push", "-q", "origin", branch)
    return oid


def snapshot(root: Path) -> dict[str, tuple]:
    """Content, size and mtime of every file and link under ``root``."""
    snap: dict[str, tuple] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            p = os.path.join(dirpath, name)
            st = os.lstat(p)
            if os.path.islink(p):
                snap[p] = ("link", os.readlink(p))
            elif os.path.isfile(p):
                with open(p, "rb") as fh:
                    digest = hashlib.sha1(fh.read()).hexdigest()
                snap[p] = ("file", digest, st.st_size, st.st_mtime_ns)
            else:
                snap[p] = ("dir",)
    return snap


@dataclass
class RepoResult:
    exit_code: int
    stdout: str
    stderr: str
    stdout_bytes: bytes = b""


@pytest.fixture
def code_root(tmp_path, monkeypatch) -> Path:
    monkeypatch.delenv("REPO_HOME", raising=False)
    root = guard(tmp_path / "code")
    root.mkdir()
    return root


@pytest.fixture
def run_repo():
    """Run ``repo`` in-process through the Click group."""

    def runner(*args: str, input: str | None = None) -> RepoResult:
        result = CliRunner().invoke(repo_cli.main, list(args), input=input)
        if result.exception and not isinstance(result.exception, SystemExit):
            raise result.exception
        return RepoResult(
            result.exit_code, result.stdout, result.stderr, result.stdout_bytes
        )

    return runner


@pytest.fixture
def run_repo_proc():
    """Run ``python -m repo_organizer`` in a subprocess (real argument routing)."""

    def runner(*args: str, cwd: Path, env: dict | None = None) -> RepoResult:
        full_env = dict(os.environ)
        full_env["PYTHONPATH"] = str(CHECKOUT / "src")
        full_env.update(env or {})
        proc = subprocess.run(
            [sys.executable, "-m", "repo_organizer", *args],
            cwd=guard(cwd),
            env=full_env,
            capture_output=True,
            check=False,
        )
        return RepoResult(
            proc.returncode,
            proc.stdout.decode(errors="surrogateescape"),
            proc.stderr.decode(errors="surrogateescape"),
            proc.stdout,
        )

    return runner


@pytest.fixture
def no_access(request):
    """chmod 000 a directory for the test and restore it afterwards."""
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("permission tests are meaningless as root")
    paths: list[Path] = []

    def lock(path: Path) -> Path:
        path.chmod(0)
        paths.append(path)
        return path

    yield lock
    for p in paths:
        p.chmod(0o755)
