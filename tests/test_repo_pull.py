"""`repo pull`: eligibility, dry-run, verification, scoped fetch and reporting.

All repositories and remotes are disposable and local; network failures are
simulated with nonexistent paths or a `core.sshCommand` stub.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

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
from repo_organizer import pull as pull_mod


def lines(output: str) -> dict[str, tuple[str, str]]:
    """Map repository -> (label, reason) from a pull report."""
    result = {}
    for line in output.splitlines():
        parts = line.split(None, 2)
        if parts and parts[0] in (
            "UPDATED",
            "UNCHANGED",
            "SKIPPED",
            "FAILED",
            "ELIGIBLE",
            "INTERRUPTED",
        ):
            result[parts[1]] = (parts[0], parts[2] if len(parts) > 2 else "")
    return result


def head(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD").strip()


def refs(repo: Path) -> dict[str, str]:
    """Ref -> object ID, or -> symref target for symbolic refs."""
    out = git(repo, "for-each-ref", "--format=%(refname) %(objectname) %(symref)")
    result = {}
    for line in out.splitlines():
        name, oid, target = (line.split(" ") + [""])[:3]
        result[name] = f"-> {target}" if target else oid
    return result


@pytest.fixture
def remote(tmp_path):
    return bare_remote(tmp_path / "remotes" / "main.git")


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


def subcommands(calls: list[list[str]]) -> list[str]:
    result = []
    for argv in calls:
        args = argv[1:]
        while args and args[0] == "-c":
            args = args[2:]
        result.append(args[0])
    return result


@pytest.fixture
def ssh_stub(tmp_path):
    def make(body: str) -> None:
        stub = tmp_path / "ssh-stub"
        stub.write_text(f"#!/bin/sh\n{body}\n")
        stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
        git(tmp_path, "config", "--global", "core.sshCommand", str(stub))

    return make


def pull(run_repo, root: Path, *extra: str):
    return run_repo("--root", str(root), "pull", *extra)


# ---- eligibility (dry-run) ---------------------------------------------------


def test_default_branches_any_name_and_remote(code_root, tmp_path, run_repo):
    clone(bare_remote(tmp_path / "r" / "m.git"), code_root / "on-main")
    clone(
        bare_remote(tmp_path / "r" / "ms.git", branch="master"), code_root / "on-master"
    )
    trunk = bare_remote(tmp_path / "r" / "t.git", branch="trunk")
    clone(trunk, code_root / "on-trunk", "-o", "upstream")
    multi = clone(bare_remote(tmp_path / "r" / "x.git"), code_root / "with-branches")
    git(multi, "branch", "feature/a")
    git(multi, "branch", "old")
    result = pull(run_repo, code_root, "--dry-run")
    assert result.exit_code == 0, result.stdout
    rows = lines(result.stdout)
    assert {k: v[0] for k, v in rows.items()} == {
        "on-main": "ELIGIBLE",
        "on-master": "ELIGIBLE",
        "on-trunk": "ELIGIBLE",
        "with-branches": "ELIGIBLE",
    }


def _skip_cases(code_root: Path, remote: Path, tmp_path: Path) -> dict[str, str]:
    feature = clone(remote, code_root / "feature")
    git(feature, "switch", "-q", "-c", "topic", "--track", "origin/main")
    detached = clone(remote, code_root / "detached")
    git(detached, "checkout", "-q", "--detach")
    dirty = clone(remote, code_root / "dirty")
    (dirty / "README").write_text("changed\n")
    untracked = clone(remote, code_root / "untracked")
    (untracked / "new.txt").write_text("x")
    init_repo(code_root / "no-upstream")
    gone = clone(remote, code_root / "gone")
    git(gone, "update-ref", "-d", "refs/remotes/origin/main")
    nohead = clone(remote, code_root / "no-remote-head")
    git(nohead, "remote", "set-head", "origin", "-d")
    renamed = clone(remote, code_root / "renamed")
    git(renamed, "branch", "-m", "main", "local-main")
    merging = clone(remote, code_root / "merging")
    git(merging, "switch", "-q", "-c", "side")
    commit_file(merging, "README", "side\n")
    git(merging, "switch", "-q", "main")
    commit_file(merging, "README", "main\n")
    git(merging, "merge", "-q", "side", check=False)
    rebasing = clone(remote, code_root / "rebasing")
    git(rebasing, "switch", "-q", "-c", "side")
    commit_file(rebasing, "README", "side\n")
    git(rebasing, "switch", "-q", "main")
    commit_file(rebasing, "README", "main\n")
    git(rebasing, "rebase", "-q", "side", check=False)
    unborn = init_repo(code_root / "unborn", commit=False)
    git(unborn, "remote", "add", "origin", str(remote))
    mirror = clone(remote, code_root / "mirror")
    git(mirror, "config", "remote.origin.mirror", "true")
    custom = clone(remote, code_root / "custom-refspec")
    git(custom, "config", "remote.origin.fetch", "+refs/heads/*:refs/custom/*")
    return {
        "feature": "not the default branch",
        "detached": "detached HEAD",
        "dirty": "dirty working tree",
        "untracked": "untracked files",
        "no-upstream": "no upstream",
        "gone": "is gone",
        "no-remote-head": "git remote set-head origin --auto",
        "renamed": "on 'local-main', not the default branch 'main'",
        "merging": "merging in progress",
        "rebasing": "rebasing in progress",
        "unborn": "no commits",
        "mirror": "mirror",
        "custom-refspec": "fetch refspec",
    }


def test_skip_reasons(code_root, remote, tmp_path, run_repo):
    expected = _skip_cases(code_root, remote, tmp_path)
    result = pull(run_repo, code_root, "--dry-run")
    assert result.exit_code == 0, result.stdout
    rows = lines(result.stdout)
    for name, reason in expected.items():
        assert rows[name][0] == "SKIPPED", (name, rows[name])
        assert reason in rows[name][1], (name, rows[name])


def test_dry_run_is_local_and_read_only(
    code_root, remote, tmp_path, run_repo, git_calls
):
    _skip_cases(code_root, remote, tmp_path)
    ok = clone(remote, code_root / "eligible")
    git(ok, "remote", "set-url", "origin", "/nonexistent/remote.git")
    before = snapshot(code_root)
    git_calls.clear()
    result = pull(run_repo, code_root, "--dry-run")
    assert result.exit_code == 0
    assert lines(result.stdout)["eligible"][0] == "ELIGIBLE"
    assert snapshot(code_root) == before
    used = set(subcommands(git_calls))
    assert not used & {"ls-remote", "fetch", "merge", "remote", "pull"}
    assert "Nothing was fetched" in result.stdout
    assert "only if a fast-forward" in result.stdout
    assert "can be fast-forwarded" not in result.stdout


# ---- real updates -----------------------------------------------------------


def test_fast_forward_reports_commit_ids(code_root, remote, run_repo):
    repo = clone(remote, code_root / "proj")
    old = head(repo)
    push_new_commit(remote)
    new = push_new_commit(remote)
    result = pull(run_repo, code_root)
    assert result.exit_code == 0, result.stdout
    label, reason = lines(result.stdout)["proj"]
    assert label == "UPDATED"
    assert reason == f"{old}..{new} (2 commits)"
    assert len(old) == len(new) == 40
    assert head(repo) == new
    assert git(repo, "rev-list", "--merges", "--count", "HEAD").strip() == "0"
    assert "Summary: 1 updated, 0 unchanged, 0 skipped, 0 failed" in result.stdout


def test_up_to_date_and_ahead(code_root, remote, run_repo):
    clone(remote, code_root / "same")
    ahead = clone(remote, code_root / "ahead")
    local = commit_file(ahead, "local.txt")
    rows = lines(pull(run_repo, code_root).stdout)
    assert rows["same"] == ("UNCHANGED", "up to date")
    assert rows["ahead"] == ("UNCHANGED", "ahead 1 (not pushed)")
    assert head(ahead) == local


def test_diverged_with_merge_friendly_config(code_root, remote, run_repo):
    repo = clone(remote, code_root / "proj")
    for key, value in (
        ("pull.rebase", "true"),
        ("merge.ff", "false"),
        ("merge.autoStash", "true"),
    ):
        git(repo, "config", key, value)
    local = commit_file(repo, "local.txt")
    push_new_commit(remote)
    result = pull(run_repo, code_root)
    assert result.exit_code == 1
    label, reason = lines(result.stdout)["proj"]
    assert label == "FAILED" and "diverged" in reason and "ahead 1, behind 1" in reason
    assert head(repo) == local
    assert git(repo, "status", "--porcelain") == ""
    assert not (repo / ".git" / "rebase-merge").exists()


def _remote_with_default(tmp_path: Path, old: str, new: str) -> Path:
    remote = bare_remote(tmp_path / "remotes" / "moved.git", branch=old)
    scratch = clone(remote, tmp_path / "scratch-moved")
    git(scratch, "push", "-q", "origin", f"{old}:{new}")
    return remote


def test_remote_default_changed_after_clone(code_root, tmp_path, run_repo):
    remote = _remote_with_default(tmp_path, "master", "main")
    repo = clone(remote, code_root / "proj")
    git(remote, "symbolic-ref", "HEAD", "refs/heads/main")
    push_new_commit(remote, "master")
    before = head(repo)
    result = pull(run_repo, code_root)
    label, reason = lines(result.stdout)["proj"]
    assert label == "SKIPPED"
    assert "'main'" in reason and "'master'" in reason and "set-head" in reason
    assert head(repo) == before
    cached = git(repo, "symbolic-ref", "refs/remotes/origin/HEAD").strip()
    assert cached == "refs/remotes/origin/master"


def test_cached_head_points_to_obsolete_branch(code_root, tmp_path, run_repo):
    remote = _remote_with_default(tmp_path, "old-default", "main")
    repo = clone(remote, code_root / "proj")
    git(remote, "symbolic-ref", "HEAD", "refs/heads/main")
    git(remote, "update-ref", "-d", "refs/heads/old-default")
    before = head(repo)
    result = pull(run_repo, code_root)
    label, reason = lines(result.stdout)["proj"]
    assert label in ("SKIPPED", "FAILED")
    assert "old-default" in reason
    assert head(repo) == before


def test_verification_failure(code_root, remote, run_repo, git_calls):
    bad = clone(remote, code_root / "a-bad")
    git(bad, "remote", "set-url", "origin", "/nonexistent/remote.git")
    good = clone(remote, code_root / "b-good")
    new = push_new_commit(remote)
    git_calls.clear()
    result = pull(run_repo, code_root)
    assert result.exit_code == 1
    rows = lines(result.stdout)
    assert rows["a-bad"][0] == "FAILED"
    assert "could not verify the remote default branch" in rows["a-bad"][1]
    assert rows["b-good"][0] == "UPDATED" and head(good) == new
    fetches = [c for c in git_calls if "fetch" in c]
    assert len(fetches) == 1  # only the good repository was fetched


@pytest.mark.parametrize("change", ["remove", "set-url"])
def test_remote_changed_during_execution(
    change, code_root, remote, tmp_path, run_repo, monkeypatch
):
    repo = clone(remote, code_root / "a-proj")
    other = clone(remote, code_root / "b-other")
    push_new_commit(remote)
    real = pull_mod.verify_remote_default

    def meddle(path, plan):
        real(path, plan)
        if path == repo:
            if change == "remove":
                git(repo, "remote", "remove", "origin")
            else:
                git(repo, "remote", "set-url", "origin", str(remote) + "-moved")

    monkeypatch.setattr(pull_mod, "verify_remote_default", meddle)
    before = head(repo)
    result = pull(run_repo, code_root)
    rows = lines(result.stdout)
    assert rows["a-proj"][0] == "FAILED"
    assert head(repo) == before and git(repo, "status", "--porcelain") == ""
    assert rows["b-other"][0] == "UPDATED" and head(other) != before
    assert result.exit_code == 1


def test_only_upstream_ref_and_branch_change(code_root, remote, tmp_path, run_repo):
    scratch = clone(remote, tmp_path / "scratch-refs")
    git(scratch, "push", "-q", "origin", "main:old")
    repo = clone(remote, code_root / "proj")
    git(repo, "config", "fetch.prune", "true")
    git(repo, "config", "fetch.pruneTags", "true")
    git(repo, "config", "remote.origin.tagOpt", "--tags")
    git(scratch, "push", "-q", "origin", ":old")  # deleted remotely
    git(scratch, "switch", "-q", "-c", "feature")
    commit_file(scratch, "f.txt")
    git(scratch, "push", "-q", "origin", "feature")
    git(scratch, "tag", "v1")
    git(scratch, "push", "-q", "origin", "v1")
    push_new_commit(remote)
    before = refs(repo)
    result = pull(run_repo, code_root)
    assert lines(result.stdout)["proj"][0] == "UPDATED", result.stdout
    after = refs(repo)
    changed = {r for r in set(before) | set(after) if before.get(r) != after.get(r)}
    assert changed == {"refs/heads/main", "refs/remotes/origin/main"}
    assert "refs/remotes/origin/old" in after


def test_hostile_configured_refspec_is_not_applied(
    code_root, remote, tmp_path, run_repo
):
    repo = clone(remote, code_root / "proj")
    git(repo, "branch", "feature")
    git(repo, "config", "--add", "remote.origin.fetch", "+refs/heads/*:refs/heads/*")
    scratch = clone(remote, tmp_path / "scratch-h")
    git(scratch, "switch", "-q", "-c", "feature")
    commit_file(scratch, "f.txt")
    git(scratch, "push", "-q", "origin", "feature")
    push_new_commit(remote)
    before = refs(repo)
    result = pull(run_repo, code_root)
    assert lines(result.stdout)["proj"][0] == "UPDATED", result.stdout
    after = refs(repo)
    assert after["refs/heads/feature"] == before["refs/heads/feature"]
    changed = {r for r in set(before) | set(after) if before.get(r) != after.get(r)}
    assert changed == {"refs/heads/main", "refs/remotes/origin/main"}


def test_ignored_file_not_overwritten(code_root, remote, tmp_path, run_repo):
    scratch = clone(remote, tmp_path / "scratch-ign")
    commit_file(scratch, ".gitignore", "local.env\n")
    git(scratch, "push", "-q", "origin", "main")
    repo = clone(remote, code_root / "proj")
    (repo / "local.env").write_text("SECRET=mine\n")
    (scratch / "local.env").write_text("SECRET=theirs\n")
    git(scratch, "add", "-f", "local.env")
    git(scratch, "commit", "-q", "-m", "track local.env")
    git(scratch, "push", "-q", "origin", "main")
    before = head(repo)
    result = pull(run_repo, code_root)
    label, reason = lines(result.stdout)["proj"]
    assert label == "FAILED", result.stdout
    assert "fast-forward failed" in reason
    assert (repo / "local.env").read_text() == "SECRET=mine\n"
    assert head(repo) == before
    assert result.exit_code == 1


def test_post_merge_hook_runs(code_root, remote, tmp_path, run_repo):
    repo = clone(remote, code_root / "proj")
    marker = tmp_path / "hook-ran"
    hook = repo / ".git" / "hooks" / "post-merge"
    hook.write_text(f'#!/bin/sh\ntouch "{marker}"\n')
    hook.chmod(0o755)
    push_new_commit(remote)
    result = pull(run_repo, code_root)
    assert lines(result.stdout)["proj"][0] == "UPDATED"
    assert marker.exists()


def test_submodule_not_updated(code_root, remote, tmp_path, run_repo):
    git(tmp_path, "config", "--global", "protocol.file.allow", "always")
    sub = bare_remote(tmp_path / "remotes" / "sub.git")
    scratch = clone(remote, tmp_path / "scratch-sub")
    git(scratch, "submodule", "add", "-q", str(sub), "sub")
    git(scratch, "commit", "-q", "-m", "add sub")
    git(scratch, "push", "-q", "origin", "main")
    repo = clone(remote, code_root / "proj", "--recurse-submodules")
    sub_before = head(repo / "sub")
    new_sub = push_new_commit(sub)
    git(scratch / "sub", "fetch", "-q", "origin")
    git(scratch / "sub", "checkout", "-q", new_sub)
    git(scratch, "commit", "-q", "-am", "bump sub")
    git(scratch, "push", "-q", "origin", "main")
    git(tmp_path, "config", "--global", "submodule.recurse", "true")
    result = pull(run_repo, code_root)
    assert lines(result.stdout)["proj"][0] == "UPDATED", result.stdout
    assert head(repo / "sub") == sub_before


# ---- batch behaviour ----------------------------------------------------------


def test_mixed_outcome_summary(code_root, remote, run_repo):
    updated = clone(remote, code_root / "a-updated")
    clone(remote, code_root / "b-unchanged")
    dirty = clone(remote, code_root / "c-dirty")
    (dirty / "README").write_text("x\n")
    init_repo(code_root / "d-no-upstream")
    diverged = clone(remote, code_root / "e-diverged")
    commit_file(diverged, "local.txt")
    git(code_root / "b-unchanged", "config", "remote.origin.url", str(remote))
    new = push_new_commit(remote)
    git(code_root / "b-unchanged", "fetch", "-q")
    git(code_root / "b-unchanged", "merge", "-q", "--ff-only", "origin/main")
    result = pull(run_repo, code_root)
    rows = {k: v[0] for k, v in lines(result.stdout).items()}
    assert rows == {
        "a-updated": "UPDATED",
        "b-unchanged": "UNCHANGED",
        "c-dirty": "SKIPPED",
        "d-no-upstream": "SKIPPED",
        "e-diverged": "FAILED",
    }
    assert "Summary: 1 updated, 1 unchanged, 2 skipped, 1 failed" in result.stdout
    assert result.exit_code == 1
    assert head(updated) == new


def test_only_skips_exit_zero(code_root, run_repo):
    init_repo(code_root / "a")
    init_repo(code_root / "b")
    result = pull(run_repo, code_root)
    assert result.exit_code == 0
    assert "Summary: 0 updated, 0 unchanged, 2 skipped, 0 failed" in result.stdout


def test_partial_failure_continues(code_root, remote, run_repo, ssh_stub):
    ssh_stub(
        'echo "git@auth.example.invalid: Permission denied (publickey)." >&2; exit 255'
    )
    first = clone(remote, code_root / "r1")
    unreachable = clone(remote, code_root / "r2")
    git(unreachable, "remote", "set-url", "origin", "/nonexistent/remote.git")
    auth = clone(remote, code_root / "r3")
    git(
        auth,
        "remote",
        "set-url",
        "origin",
        "ssh://git@auth.example.invalid/team/r3.git",
    )
    fourth = clone(remote, code_root / "r4")
    new = push_new_commit(remote)
    cwd = os.getcwd()
    result = pull(run_repo, code_root)
    rows = lines(result.stdout)
    assert rows["r1"][0] == rows["r4"][0] == "UPDATED"
    assert rows["r2"][0] == rows["r3"][0] == "FAILED"
    assert "Permission denied" in rows["r3"][1]
    assert head(first) == head(fourth) == new
    assert result.exit_code == 1
    assert os.getcwd() == cwd


def test_credentials_redacted_in_reasons(code_root, remote, run_repo, ssh_stub):
    message = "fatal: could not read from ssh://git@auth.example.invalid/x"
    ssh_stub(f'echo "{message}" >&2; exit 255')
    repo = clone(remote, code_root / "proj")
    git(
        repo, "remote", "set-url", "origin", "ssh://git@auth.example.invalid/team/x.git"
    )
    result = pull(run_repo, code_root)
    assert "ssh://***@auth.example.invalid" in result.stdout
    assert "ssh://git@" not in result.stdout


def test_fetch_timeout(code_root, remote, run_repo, monkeypatch, ssh_stub):
    ssh_stub("sleep 30")
    hang = clone(remote, code_root / "a-hang")
    git(hang, "remote", "set-url", "origin", "ssh://git@hang.example/team/x.git")
    ok = clone(remote, code_root / "b-ok")
    new = push_new_commit(remote)
    monkeypatch.setattr(pull_mod, "verify_remote_default", lambda path, plan: None)
    monkeypatch.setattr(pull_mod, "NETWORK_TIMEOUT", 1.0)
    result = pull(run_repo, code_root)
    rows = lines(result.stdout)
    assert rows["a-hang"][0] == "FAILED" and "timed out" in rows["a-hang"][1]
    assert rows["b-ok"][0] == "UPDATED" and head(ok) == new


@pytest.mark.parametrize("change", ["untracked", "head"])
def test_change_after_fetch(change, code_root, remote, run_repo, monkeypatch):
    repo = clone(remote, code_root / "proj")
    push_new_commit(remote)
    real = pull_mod.fetch_upstream

    def meddle(path, plan):
        real(path, plan)
        if change == "untracked":
            (path / "surprise.txt").write_text("x")
        else:
            commit_file(path, "moved.txt")

    monkeypatch.setattr(pull_mod, "fetch_upstream", meddle)
    expected_head = None if change == "head" else head(repo)
    result = pull(run_repo, code_root)
    label, reason = lines(result.stdout)["proj"]
    assert label == "FAILED" and "changed during update" in reason
    if expected_head:
        assert head(repo) == expected_head
    assert result.exit_code == 1


def test_interrupt_mid_batch(code_root, remote, run_repo, monkeypatch):
    repos = [clone(remote, code_root / n) for n in ("r1", "r2", "r3")]
    old = head(repos[0])
    new = push_new_commit(remote)
    real = pull_mod.fetch_upstream

    def interrupt_second(path, plan):
        if path == repos[1]:
            raise KeyboardInterrupt
        real(path, plan)

    monkeypatch.setattr(pull_mod, "fetch_upstream", interrupt_second)
    result = pull(run_repo, code_root)
    rows = lines(result.stdout)
    assert rows["r1"][0] == "UPDATED" and head(repos[0]) == new
    assert rows["r2"][0] == "INTERRUPTED" and head(repos[1]) == old
    assert "r3" not in rows and head(repos[2]) == old
    assert "1 not processed" in result.stdout
    assert result.exit_code == 130


def test_pull_git_allow_list(code_root, remote, tmp_path, run_repo, git_calls):
    clone(remote, code_root / "a-update")
    ahead = clone(remote, code_root / "b-ahead")
    commit_file(ahead, "x.txt")
    diverged = clone(remote, code_root / "c-diverged")
    commit_file(diverged, "y.txt")
    dirty = clone(remote, code_root / "d-dirty")
    (dirty / "README").write_text("z")
    init_repo(code_root / "e-none")
    push_new_commit(remote)
    git_calls.clear()
    pull(run_repo, code_root)
    allowed = {
        "version",
        "rev-parse",
        "symbolic-ref",
        "for-each-ref",
        "config",
        "status",
        "merge-base",
        "rev-list",
        "ls-remote",
        "fetch",
        "merge",
    }
    assert set(subcommands(git_calls)) <= allowed
    for argv in git_calls:
        sub = subcommands([argv])[0]
        if sub == "merge":
            assert "--ff-only" in argv and "--no-overwrite-ignore" in argv
        if sub == "config":
            assert "--get" in argv
        if sub == "fetch":
            assert "--no-tags" in argv and "--refmap=" in argv and "--no-prune" in argv
    forbidden = {"pull", "rebase", "reset", "stash", "checkout", "switch", "clean"}
    forbidden |= {"push", "submodule", "branch", "remote", "update-ref", "gc"}
    assert not set(subcommands(git_calls)) & forbidden
