"""Test fixtures: fully isolated, disposable Git repositories.

Every repository lives under pytest's temporary directory. The ``guard``
helper refuses to run Git or the CLI anywhere else, in particular inside this
dev-utils checkout.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from click.testing import CliRunner

from git_branch_cleanup import cli as cli_module

CHECKOUT = Path(__file__).resolve().parents[1]

pytest_plugins = ["organizer_support"]
_TEMP_ROOT: Path | None = None


def guard(path: Path) -> Path:
    """Assert ``path`` is a disposable test location, never a real checkout."""
    resolved = Path(path).resolve()
    assert _TEMP_ROOT is not None, "temporary root not initialised"
    if not resolved.is_relative_to(_TEMP_ROOT):
        raise RuntimeError(
            f"refusing to operate outside the test temp root: {resolved}"
        )
    if resolved.is_relative_to(CHECKOUT):
        raise RuntimeError(
            f"refusing to operate inside the dev-utils checkout: {resolved}"
        )
    return resolved


def git(cwd: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=guard(cwd),
        capture_output=True,
        text=True,
        check=False,
    )
    if check and proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {proc.stderr}")
    return proc.stdout


@pytest.fixture(autouse=True, scope="session")
def _temp_root(tmp_path_factory):
    global _TEMP_ROOT
    _TEMP_ROOT = tmp_path_factory.getbasetemp().resolve()
    if _TEMP_ROOT.is_relative_to(CHECKOUT):
        raise RuntimeError("pytest temp directory must be outside the checkout")
    yield


@pytest.fixture(autouse=True)
def isolated_git(tmp_path, monkeypatch):
    """Isolate Git from the user's configuration and environment."""
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    home = tmp_path / "home"
    home.mkdir()
    gitconfig = home / "gitconfig"
    gitconfig.write_text(
        "[user]\n\tname = Test\n\temail = test@example.invalid\n"
        "[init]\n\tdefaultBranch = main\n"
        "[commit]\n\tgpgsign = false\n"
        "[advice]\n\tdetachedHead = false\n"
    )
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "0")
    # Never let a test fall back to the real checkout as working directory.
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)
    yield


@dataclass
class Repo:
    """A working clone plus its local bare remote."""

    path: Path
    remote: Path | None
    _n: int = 0

    def git(self, *args: str, check: bool = True) -> str:
        return git(self.path, *args, check=check)

    def oid(self, rev: str) -> str:
        return self.git("rev-parse", "--verify", rev).strip()

    def commit(self, message: str = "change") -> str:
        self._n += 1
        f = self.path / f"file{self._n}.txt"
        f.write_text(f"{message} {self._n}\n")
        self.git("add", f.name)
        self.git("commit", "-q", "-m", message)
        return self.oid("HEAD")

    def branches(self) -> set[str]:
        out = self.git("for-each-ref", "--format=%(refname:short)", "refs/heads/")
        return set(out.splitlines())

    def refs(self) -> str:
        return self.git("for-each-ref", "--format=%(refname) %(objectname)")

    def remote_git(self, *args: str) -> str:
        assert self.remote is not None
        return git(self.remote, *args)

    def delete_on_remote(self, branch: str) -> None:
        """Delete a branch directly in the bare remote (local tracking ref stays)."""
        self.remote_git("update-ref", "-d", f"refs/heads/{branch}")

    # ---- branch scenarios -------------------------------------------------

    def merged_gone(self, name: str, *, base: str = "main") -> str:
        """Pushed branch merged into ``base`` and then deleted on the remote."""
        self.git("switch", "-q", "-c", name, base)
        tip = self.commit(f"work on {name}")
        self.git("push", "-q", "-u", "origin", name)
        self.git("switch", "-q", base)
        self.git("merge", "-q", "--no-ff", "-m", f"Merge {name}", name)
        self.git("push", "-q", "origin", base)
        self.delete_on_remote(name)
        return tip

    def unmerged_gone(self, name: str) -> str:
        self.git("switch", "-q", "-c", name, "main")
        tip = self.commit(f"unmerged {name}")
        self.git("push", "-q", "-u", "origin", name)
        self.git("switch", "-q", "main")
        self.delete_on_remote(name)
        return tip

    def active(self, name: str, message: str = "active") -> str:
        self.git("switch", "-q", "-c", name, "main")
        tip = self.commit(message)
        self.git("push", "-q", "-u", "origin", name)
        self.git("switch", "-q", "main")
        return tip

    def local_only(self, name: str, message: str = "local") -> str:
        self.git("switch", "-q", "-c", name, "main")
        tip = self.commit(message)
        self.git("switch", "-q", "main")
        return tip

    def squash_merged_gone(self, name: str) -> str:
        self.git("switch", "-q", "-c", name, "main")
        self.commit(f"{name} part 1")
        tip = self.commit(f"{name} part 2")
        self.git("push", "-q", "-u", "origin", name)
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--squash", name)
        self.git("commit", "-q", "-m", f"Squash {name}")
        self.git("push", "-q", "origin", "main")
        self.delete_on_remote(name)
        return tip


@pytest.fixture
def make_repo(tmp_path):
    """Factory: ``make_repo(remote_name="origin", default="main")``."""
    counter = {"n": 0}

    def factory(
        remote_name: str = "origin", default: str = "main", with_remote: bool = True
    ) -> Repo:
        counter["n"] += 1
        base = guard(tmp_path / f"r{counter['n']}")
        base.mkdir()
        work = base / "work"
        if not with_remote:
            git(base, "init", "-q", "-b", default, "work")
            repo = Repo(work, None)
            repo.commit("initial")
            return repo
        bare = base / "remote.git"
        git(base, "init", "-q", "--bare", "-b", default, "remote.git")
        git(base, "init", "-q", "-b", default, "work")
        repo = Repo(work, bare)
        repo.git("remote", "add", remote_name, str(bare))
        repo.commit("initial")
        repo.git("push", "-q", "-u", remote_name, default)
        repo.git("remote", "set-head", remote_name, "--auto")
        return repo

    return factory


@pytest.fixture
def repo(make_repo: Callable[..., Repo]) -> Repo:
    return make_repo()


@dataclass
class CliResult:
    exit_code: int
    output: str


@pytest.fixture
def run_cli(monkeypatch):
    """Run the CLI in-process with ``cwd`` set to a guarded test directory."""

    def runner(
        cwd: Path,
        *args: str,
        input: str | None = None,
        interactive: bool = False,
    ) -> CliResult:
        monkeypatch.chdir(guard(cwd))
        monkeypatch.setattr(cli_module, "_stdin_is_interactive", lambda: interactive)
        result = CliRunner().invoke(cli_module.main, list(args), input=input)
        if result.exception and not isinstance(result.exception, SystemExit):
            raise result.exception
        return CliResult(result.exit_code, result.output)

    return runner
