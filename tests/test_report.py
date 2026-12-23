"""Preview report content and the read-only guarantee."""

import hashlib
import os

from helpers import rows, summary


def _example(repo, tmp_path):
    repo.merged_gone("feature/login")
    repo.merged_gone("fix/session")
    repo.unmerged_gone("feature/payment")
    repo.local_only("local-experiment")
    repo.active("feature/search")
    repo.merged_gone("feature/profile")
    repo.git("worktree", "add", "-q", str(tmp_path / "wt"), "feature/profile")


def test_report_layout_after_refresh(run_cli, repo, tmp_path):
    _example(repo, tmp_path)
    result = run_cli(repo.path, "--refresh")
    out = result.output
    lines = out.splitlines()
    assert lines[0].startswith("Repository: ")
    assert lines[1] == "Current branch: main"
    assert lines[2] == "Remote: origin"
    assert lines[3] == "Base: origin/main (verified against remote)"
    assert lines[4] == "Remote refresh: 'origin' was refreshed in this run"
    assert "\nCandidates\n" in out and "\nSkipped\n" in out
    got = rows(out)
    assert [n for n, (s, _) in got.items() if s == "Candidates"] == [
        "feature/login",
        "fix/session",
    ]
    assert sum(1 for s, _ in got.values() if s == "Skipped") == 5
    assert summary(out) == "Summary: 2 candidates, 5 skipped"


def test_preview_reports_potential_candidates_and_no_refresh(run_cli, repo, tmp_path):
    _example(repo, tmp_path)
    # Simulate an earlier fetch that already pruned these refs.
    for name in ("feature/login", "fix/session", "feature/payment", "feature/profile"):
        repo.git("update-ref", "-d", f"refs/remotes/origin/{name}")
    result = run_cli(repo.path)
    out = result.output
    assert result.exit_code == 0
    assert "Base: origin/main (not verified against remote)" in out
    assert (
        "Remote refresh: not performed; upstream status is based on local "
        "remote-tracking refs and is unverified"
    ) in out
    assert "Potential candidates (not verified against remote; use --refresh)" in out
    assert "\nCandidates\n" not in out
    assert rows(out)["feature/login"][0] == "Potential candidates"
    assert summary(out) == "Summary: 0 candidates, 2 potential candidates, 5 skipped"


def test_branch_with_stale_tracking_ref_is_active_until_refresh(run_cli, repo):
    repo.merged_gone("feature/login")  # deleted on remote, tracking ref still local
    assert rows(run_cli(repo.path).output)["feature/login"] == (
        "Skipped",
        "Active upstream",
    )
    assert (
        rows(run_cli(repo.path, "--refresh").output)["feature/login"][0] == "Candidates"
    )


# ---- read-only guarantee (task 6.2) --------------------------------------------


def _snapshot(repo):
    gitdir = repo.path / ".git"
    logs = sorted(
        (str(p.relative_to(gitdir)), p.read_bytes())
        for p in (gitdir / "logs").rglob("*")
        if p.is_file()
    )
    files = sorted(str(p.relative_to(gitdir)) for p in gitdir.rglob("*") if p.is_file())
    return {
        "refs": repo.git("for-each-ref", "--format=%(refname) %(objectname) %(symref)"),
        "config": repo.git("config", "--local", "--list"),
        "index": hashlib.sha256((gitdir / "index").read_bytes()).hexdigest(),
        "status": repo.git("status", "--porcelain", "--ignored"),
        "logs": logs,
        "files": files,
        "stash": repo.git("stash", "list"),
    }


def test_preview_and_dry_run_do_not_modify_anything(run_cli, repo, tmp_path):
    _example(repo, tmp_path)
    repo.git("tag", "v1")
    repo.git("config", "branch-cleanup.protect", "release/*")
    before = _snapshot(repo)
    for args in ((), ("--dry-run",), ("--protect", "x*")):
        result = run_cli(repo.path, *args)
        assert result.exit_code == 0
        assert _snapshot(repo) == before


def test_preview_does_not_contact_remote(run_cli, repo):
    repo.merged_gone("feature/login")
    repo.git("remote", "set-url", "origin", str(repo.path.parent / "gone.git"))
    os.rename(repo.remote, repo.path.parent / "moved.git")
    before = _snapshot(repo)
    result = run_cli(repo.path)
    assert result.exit_code == 0
    assert _snapshot(repo) == before
