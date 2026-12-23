"""`repo status`: offline, read-only overview."""

from __future__ import annotations

import pytest
from conftest import git
from organizer_support import (
    bare_remote,
    clone,
    commit_file,
    init_repo,
    push_new_commit,
    snapshot,
)

from git_common import git as gitmod
from repo_organizer import state as state_mod


def table(output: str) -> dict[str, tuple[str, str, str]]:
    """Parse the status table by the header's column offsets."""
    lines = output.splitlines()
    header = lines[0]
    assert header.split() == ["Repository", "Branch", "State", "Tracking"]
    starts = [header.index(h) for h in ("Branch", "State", "Tracking")]
    rows = {}
    for line in lines[2:]:
        if not line.strip():
            break
        name = line[: starts[0]].strip()
        cells = [
            line[a:b].strip() for a, b in zip(starts, [*starts[1:], None], strict=True)
        ]
        rows[name] = tuple(cells)
    return rows


@pytest.fixture
def remote(tmp_path):
    return bare_remote(tmp_path / "remotes" / "proj.git")


def _conflict_setup(repo):
    """Create branch `other` that conflicts with `main` on README."""
    git(repo, "switch", "-q", "-c", "other")
    commit_file(repo, "README", "other\n", "other")
    git(repo, "switch", "-q", "main")
    commit_file(repo, "README", "main\n", "main")


def test_status_table(code_root, remote, run_repo):
    clean = clone(remote, code_root / "dev-utils")
    mod = clone(remote, code_root / "inference-lab")
    commit_file(mod, "a.txt")
    commit_file(mod, "b.txt")
    (mod / "README").write_text("edited\n")
    result = run_repo("--root", str(code_root), "status")
    assert result.exit_code == 0, result.stderr
    rows = table(result.stdout)
    assert rows["dev-utils"] == ("main", "clean", "up-to-date")
    assert rows["inference-lab"] == ("main", "modified", "ahead 2")
    assert "Summary: 2 repositories, 1 clean, 1 not clean, 0 errors" in result.stdout
    assert "last fetch" in result.stdout and "nothing was fetched" in result.stdout
    assert "\x1b" not in result.stdout
    assert clean.exists()


def test_working_tree_states(code_root, remote, run_repo):
    staged = clone(remote, code_root / "staged")
    (staged / "new.txt").write_text("x")
    git(staged, "add", "new.txt")
    unstaged = clone(remote, code_root / "unstaged")
    (unstaged / "README").write_text("changed\n")
    untracked = clone(remote, code_root / "untracked")
    (untracked / "loose.txt").write_text("x")
    for r in (staged, unstaged, untracked):
        git(r, "config", "status.showUntrackedFiles", "no")
    git(untracked, "config", "--global", "status.showUntrackedFiles", "no")
    rows = table(run_repo("--root", str(code_root), "status").stdout)
    assert rows["staged"][1] == "modified"
    assert rows["unstaged"][1] == "modified"
    assert rows["untracked"][1] == "untracked"


def test_in_progress_operations(code_root, run_repo):
    merging = init_repo(code_root / "merging")
    _conflict_setup(merging)
    git(merging, "merge", "-q", "other", check=False)
    rebasing = init_repo(code_root / "rebasing")
    _conflict_setup(rebasing)
    git(rebasing, "rebase", "-q", "other", check=False)
    picking = init_repo(code_root / "picking")
    _conflict_setup(picking)
    git(picking, "cherry-pick", "other", check=False)
    reverting = init_repo(code_root / "reverting")
    commit_file(reverting, "README", "two\n")
    commit_file(reverting, "README", "three\n")
    git(reverting, "revert", "--no-edit", "HEAD~1", check=False)
    bisecting = init_repo(code_root / "bisecting")
    commit_file(bisecting, "f.txt")
    git(bisecting, "bisect", "start")
    conflicted = init_repo(code_root / "conflicted")
    _conflict_setup(conflicted)
    git(conflicted, "merge", "-q", "other", check=False)
    (conflicted / ".git" / "MERGE_HEAD").unlink()  # conflict entries remain
    rows = table(run_repo("--root", str(code_root), "status").stdout)
    assert rows["merging"][1] == "merging"
    assert rows["rebasing"][1] == "rebasing"
    assert rows["picking"][1] == "cherry-picking"
    assert rows["reverting"][1] == "reverting"
    assert rows["bisecting"][1] == "bisecting"
    assert rows["conflicted"][1] == "conflicted"


def test_tracking_states(code_root, remote, tmp_path, run_repo):
    ahead = clone(remote, code_root / "ahead")
    commit_file(ahead, "a1")
    commit_file(ahead, "a2")
    behind = clone(remote, code_root / "behind")
    diverged = clone(remote, code_root / "diverged")
    for _ in range(3):
        push_new_commit(remote)
    git(behind, "fetch", "-q")
    commit_file(diverged, "d1")
    git(diverged, "fetch", "-q")
    git(diverged, "reset", "-q", "--hard", "origin/main~2")
    commit_file(diverged, "d2")
    # diverged: ahead 1, behind 2
    no_up = init_repo(code_root / "no-upstream")
    gone = clone(remote, code_root / "gone")
    git(gone, "switch", "-q", "-c", "topic")
    git(gone, "push", "-q", "-u", "origin", "topic")
    git(gone, "update-ref", "-d", "refs/remotes/origin/topic")
    detached = clone(remote, code_root / "detached")
    git(detached, "checkout", "-q", "--detach")
    unborn = init_repo(code_root / "unborn", commit=False)
    rows = table(run_repo("--root", str(code_root), "status").stdout)
    assert rows["ahead"][2] == "ahead 2"
    assert rows["behind"][2] == "behind 3"
    assert rows["diverged"][2] == "ahead 1, behind 2"
    assert rows["no-upstream"][2] == "no upstream"
    assert rows["gone"][2] == "upstream gone"
    assert rows["detached"][:3:2] == ("(detached)", "detached")
    assert rows["unborn"] == ("main", "clean", "no commits")
    assert no_up.exists() and unborn.exists()


def test_non_origin_upstream(code_root, remote, tmp_path, run_repo):
    repo = clone(remote, code_root / "multi")
    other = bare_remote(tmp_path / "remotes" / "other.git")
    git(repo, "remote", "add", "upstream", str(other))
    git(repo, "fetch", "-q", "upstream")
    git(repo, "switch", "-q", "-c", "track", "upstream/main")
    push_new_commit(other)
    git(repo, "fetch", "-q", "upstream")
    rows = table(run_repo("--root", str(code_root), "status").stdout)
    assert rows["multi"] == ("track", "clean", "behind 1")


def test_linked_worktree(code_root, remote, run_repo):
    main = clone(remote, code_root / "main")
    git(main, "worktree", "add", "-q", "-b", "feat", str(code_root / "main-feat"))
    rows = table(run_repo("--root", str(code_root), "status").stdout)
    assert rows["main-feat"] == ("feat", "clean", "no upstream")


def test_inspection_error(code_root, remote, run_repo):
    clone(remote, code_root / "a")
    bad = clone(remote, code_root / "b")
    clone(remote, code_root / "c")
    (bad / ".git" / "HEAD").write_text("garbage\n")
    result = run_repo("--root", str(code_root), "status")
    assert result.exit_code == 1
    rows = table(result.stdout)
    assert set(rows) == {"a", "b", "c"}
    assert rows["b"][1] == "error"
    assert "b:" in result.stderr
    assert "Traceback" not in result.stderr


def test_empty_root_status(code_root, run_repo):
    result = run_repo("--root", str(code_root), "status")
    assert result.exit_code == 0
    assert "Summary: 0 repositories" in result.stdout


def test_old_git_rejected(code_root, monkeypatch, run_repo):
    init_repo(code_root / "x")
    real = gitmod.run_git

    def fake(repo, *args, **kw):
        if args == ("version",):
            return gitmod.GitResult(args, 0, "git version 2.35.1\n", "")
        return real(repo, *args, **kw)

    monkeypatch.setattr(gitmod, "run_git", fake)
    result = run_repo("--root", str(code_root), "status")
    assert result.exit_code == 1
    assert "2.36" in result.stderr


def test_git_missing(code_root, monkeypatch, run_repo, tmp_path):
    init_repo(code_root / "x")
    empty = tmp_path / "emptybin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    result = run_repo("--root", str(code_root), "status")
    assert result.exit_code == 1
    assert "Git could not be found" in result.stderr
    assert "Traceback" not in result.stderr


def test_status_is_read_only_and_offline(code_root, remote, run_repo):
    a = clone(remote, code_root / "a")
    (a / "README").write_text("dirty\n")
    (a / "untracked").write_text("x")
    b = clone(remote, code_root / "b")
    commit_file(b, "local")
    git(a, "remote", "set-url", "origin", "/nonexistent/remote.git")
    git(b, "remote", "set-url", "origin", "ssh://unreachable.invalid/x.git")
    before = snapshot(code_root)
    result = run_repo("--root", str(code_root), "status")
    assert result.exit_code == 0
    assert snapshot(code_root) == before


def test_porcelain_rename_entry_parsing():
    st = state_mod.RepoState(path=None, gitdir=None)  # type: ignore[arg-type]
    out = (
        "# branch.oid abc\0# branch.head main\0"
        "2 R. N... 100644 100644 100644 a b R100 new\0old\0"
        "? u\0"
    )
    state_mod.parse_status(st, out)
    assert (st.staged, st.unstaged, st.untracked) == (1, 0, 1)
