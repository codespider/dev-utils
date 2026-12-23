"""State collection and classification against real disposable repositories."""

import subprocess

from conftest import git
from helpers import rows, summary

from git_branch_cleanup import core


def collect(repo, *, remote="origin", refreshed=False, base=None, protect=()):
    r = core.discover(repo.path)
    remotes = core.list_remotes(r)
    head = core.query_remote_head(r, remote) if refreshed else None
    return core.collect_state(
        r,
        remotes=remotes,
        remote=remote,
        base_arg=base,
        protect=protect,
        refreshed=refreshed,
        remote_head=head,
    )


def reasons(state):
    return {d.branch.name: d.reason for d in core.classify(state)}


# ---- collection (task 5.1) ------------------------------------------------------


def test_collects_upstream_categories(repo, tmp_path):
    repo.active("feature/active")
    repo.merged_gone("feature/gone")
    repo.git("update-ref", "-d", "refs/remotes/origin/feature/gone")
    repo.local_only("local-only")
    repo.git("branch", "--track", "tracks-local", "main")
    fork = tmp_path / "fork.git"
    git(tmp_path, "init", "-q", "--bare", "fork.git")
    repo.git("remote", "add", "fork", str(fork))
    repo.git("switch", "-q", "-c", "on-fork", "main")
    repo.git("push", "-q", "-u", "fork", "on-fork")
    repo.git("switch", "-q", "main")

    state = collect(repo)
    got = reasons(state)
    assert got["feature/active"] is core.Reason.ACTIVE
    assert got["feature/gone"] is core.Reason.ELIGIBLE
    assert got["local-only"] is core.Reason.NO_UPSTREAM
    assert got["tracks-local"] is core.Reason.LOCAL_UPSTREAM
    assert got["on-fork"] is core.Reason.OTHER_REMOTE
    gone = state.branch("feature/gone")
    assert gone.cfg_remote == ("origin",)
    assert gone.upstream_ref == "refs/remotes/origin/feature/gone"


def test_unmapped_refspec_is_ambiguous(repo):
    repo.git(
        "config",
        "--replace-all",
        "remote.origin.fetch",
        "+refs/heads/main:refs/remotes/origin/main",
    )
    repo.git("branch", "topic", "main")
    repo.git("config", "branch.topic.remote", "origin")
    repo.git("config", "branch.topic.merge", "refs/heads/topic")
    state = collect(repo)
    d = next(d for d in core.classify(state) if d.branch.name == "topic")
    assert d.reason is core.Reason.AMBIGUOUS
    assert "fetch refspec" in d.text


def test_linked_worktree_checkout_collected(repo, tmp_path):
    repo.merged_gone("feature/profile")
    wt = tmp_path / "wt-profile"
    repo.git("worktree", "add", "-q", str(wt), "feature/profile")
    state = collect(repo)
    assert state.worktree_branches["refs/heads/feature/profile"] == str(wt.resolve())
    assert reasons(state)["feature/profile"] is core.Reason.WORKTREE


def test_linked_worktree_mid_rebase_is_protected(repo, tmp_path):
    repo.merged_gone("feature/rebasing")
    repo.git("update-ref", "-d", "refs/remotes/origin/feature/rebasing")
    wt = tmp_path / "wt-rebase"
    repo.git("worktree", "add", "-q", str(wt), "feature/rebasing")
    proc = subprocess.run(
        ["git", "rebase", "-q", "--force-rebase", "--exec", "false", "HEAD~1"],
        cwd=wt,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0  # stopped: rebase in progress
    state = collect(repo)
    assert "refs/heads/feature/rebasing" not in state.worktree_branches
    d = next(d for d in core.classify(state) if d.branch.name == "feature/rebasing")
    assert d.reason is core.Reason.IN_PROGRESS
    assert "Rebase in progress" in d.text and "wt-rebase" in d.text


def test_bisect_in_progress_is_protected(repo, tmp_path):
    repo.merged_gone("feature/bisecting")
    wt = tmp_path / "wt-bisect"
    repo.git("worktree", "add", "-q", str(wt), "feature/bisecting")
    git(wt, "bisect", "start")
    git(wt, "checkout", "-q", "HEAD~1")
    state = collect(repo)
    d = next(d for d in core.classify(state) if d.branch.name == "feature/bisecting")
    assert d.reason is core.Reason.IN_PROGRESS
    assert "Bisect" in d.text


# ---- end-to-end classification (task 5.3) ---------------------------------------


def test_classification_end_to_end(run_cli, repo, tmp_path):
    repo.merged_gone("feature/login")
    repo.merged_gone("fix/session")
    repo.unmerged_gone("feature/payment")
    repo.squash_merged_gone("feature/squashed")
    repo.merged_gone("develop")
    repo.active("feature/search", message="remove gone origin handling")
    repo.local_only("local-experiment", message="origin gone")
    repo.merged_gone("feature/profile")
    repo.git("worktree", "add", "-q", str(tmp_path / "wt"), "feature/profile")

    result = run_cli(repo.path, "--refresh")
    assert result.exit_code == 0, result.output
    got = rows(result.output)
    assert got["feature/login"] == ("Candidates", "Upstream gone, merged")
    assert got["fix/session"] == ("Candidates", "Upstream gone, merged")
    assert got["feature/payment"] == ("Skipped", "Contains unmerged commits")
    assert got["feature/squashed"] == ("Skipped", "Contains unmerged commits")
    assert got["develop"] == ("Skipped", "Protected branch")
    assert got["feature/search"] == ("Skipped", "Active upstream")
    assert got["local-experiment"] == ("Skipped", "No upstream")
    assert got["feature/profile"][1].startswith("Checked out in another worktree")
    assert got["main"] == ("Skipped", "Current branch")
    assert summary(result.output) == "Summary: 2 candidates, 7 skipped"


def test_current_branch_is_never_a_candidate(run_cli, repo):
    repo.merged_gone("feature/login")
    repo.git("switch", "-q", "feature/login")
    result = run_cli(repo.path, "--refresh")
    assert rows(result.output)["feature/login"] == ("Skipped", "Current branch")


def test_non_standard_default_branch_is_protected(run_cli, make_repo):
    repo = make_repo(default="trunk")
    repo.git("switch", "-q", "--detach", "trunk")
    result = run_cli(repo.path, "--refresh")
    assert rows(result.output)["trunk"] == ("Skipped", "Default branch")
    assert "Base: origin/trunk (verified against remote)" in result.output


def test_tracks_other_remote_end_to_end(run_cli, repo, tmp_path):
    fork = tmp_path / "fork.git"
    git(tmp_path, "init", "-q", "--bare", "fork.git")
    repo.git("remote", "add", "fork", str(fork))
    repo.git("switch", "-q", "-c", "wip", "main")
    repo.git("push", "-q", "-u", "fork", "wip")
    repo.git("switch", "-q", "main")
    git(fork, "update-ref", "-d", "refs/heads/wip")
    repo.git("fetch", "-q", "--prune", "fork")
    result = run_cli(repo.path, "--refresh", "--remote", "origin")
    assert rows(result.output)["wip"] == ("Skipped", "Tracks another remote ('fork')")


def test_unicode_and_punctuation_branch_names(run_cli, repo):
    names = ["feature/añadir-π", "fix/a.b_c+d", "user/o'neil"]
    for name in names:
        repo.merged_gone(name)
    result = run_cli(repo.path, "--refresh")
    got = rows(result.output)
    for name in names:
        assert got[name] == ("Candidates", "Upstream gone, merged"), result.output


def test_protect_option_and_config_combined(run_cli, repo):
    for name in ("release/1", "hotfix-2", "feature/ok"):
        repo.merged_gone(name)
    repo.git("config", "--add", "branch-cleanup.protect", "release/*")
    config_before = repo.git("config", "--local", "--list")
    result = run_cli(repo.path, "--refresh", "--protect", "hotfix-*")
    got = rows(result.output)
    assert got["release/1"] == ("Skipped", "Protected branch (matches 'release/*')")
    assert got["hotfix-2"] == ("Skipped", "Protected branch (matches 'hotfix-*')")
    assert got["feature/ok"][0] == "Candidates"
    assert repo.git("config", "--local", "--list") == config_before


def test_merged_into_base_but_not_head(run_cli, repo, tmp_path):
    # Another clone merges feature/late into origin/main; local main stays behind.
    repo.git("switch", "-q", "-c", "feature/late", "main")
    repo.commit("late work")
    repo.git("push", "-q", "-u", "origin", "feature/late")
    repo.git("switch", "-q", "main")
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", str(repo.remote), "other")
    git(other, "merge", "-q", "--no-ff", "-m", "merge late", "origin/feature/late")
    git(other, "push", "-q", "origin", "main")
    git(other, "push", "-q", "origin", "--delete", "feature/late")
    result = run_cli(repo.path, "--refresh")
    section, text = rows(result.output)["feature/late"]
    assert section == "Skipped"
    assert text.startswith("Not merged into current HEAD")
    assert "update the current branch" in text


# ---- in-progress operations (task 5.4) ------------------------------------------


def test_unattributable_rebase_disables_deletion(run_cli, repo):
    repo.merged_gone("feature/login")
    (repo.path / ".git" / "rebase-merge").mkdir()
    result = run_cli(repo.path, "--apply", interactive=True, input="y\n")
    assert result.exit_code == 1
    assert "could not be attributed to a branch" in result.output
    assert "No branches were deleted" in result.output
    assert "feature/login" in repo.branches()
