"""Table-driven tests of the pure eligibility policy (no Git involved)."""

from dataclasses import replace
from pathlib import Path

import pytest

from git_branch_cleanup.core import (
    Base,
    BranchInfo,
    Reason,
    Repo,
    RepoState,
    classify,
    classify_branch,
    map_to_tracking_ref,
    refresh_config_problem,
)

ORIGIN = "refs/remotes/origin/"


def branch(name="feature/x", **kw) -> BranchInfo:
    """A branch that is eligible unless overridden."""
    defaults = dict(
        name=name,
        oid="a" * 40,
        cfg_remote=("origin",),
        cfg_merge=(f"refs/heads/{name}",),
        upstream_ref=ORIGIN + name,
        merged_base=True,
        merged_head=True,
    )
    defaults.update(kw)
    return BranchInfo(**defaults)


def state(*branches: BranchInfo, **kw) -> RepoState:
    default = RepoState(
        repo=Repo(Path("/r"), Path("/r/.git")),
        head_ref="refs/heads/main",
        head_oid="b" * 40,
        branches=branches,
        remotes=("origin", "fork"),
        remote="origin",
        remote_refs=frozenset({ORIGIN + "main", ORIGIN + "feature/active"}),
        base=Base(ORIGIN + "main", "c" * 40, "origin/main", "verified against remote"),
        base_problem=None,
        default_names=frozenset({"main"}),
        worktree_branches={"refs/heads/main": "/r"},
        in_progress={},
        protect_patterns=(),
        blockers=(),
        refreshed=True,
    )
    return replace(default, **kw)


def reason(b: BranchInfo, **kw) -> Reason:
    return classify_branch(state(b, **kw), b).reason


def test_eligible_after_refresh():
    d = classify_branch(state(branch()), branch())
    assert d.reason is Reason.ELIGIBLE and d.candidate and not d.potential
    assert d.text == "Upstream gone, merged"


def test_unrefreshed_is_only_potential():
    b = branch()
    d = classify_branch(state(b, refreshed=False), b)
    assert d.reason is Reason.ELIGIBLE and d.potential and not d.candidate


@pytest.mark.parametrize(
    ("b", "overrides", "expected"),
    [
        (branch("main"), {}, Reason.CURRENT),
        (branch("wt"), {"worktree_branches": {"refs/heads/wt": "/w"}}, Reason.WORKTREE),
        (
            branch("rb"),
            {"in_progress": {"rb": "Rebase in progress in /w"}},
            Reason.IN_PROGRESS,
        ),
        (branch("trunk"), {"default_names": frozenset({"trunk"})}, Reason.DEFAULT),
        (
            branch("release"),
            {"base": Base(ORIGIN + "release", "c" * 40, "origin/release", "")},
            Reason.BASE,
        ),
        (
            branch("local-base"),
            {"base": Base("refs/heads/local-base", "c" * 40, "x", "")},
            Reason.BASE,
        ),
        (branch("master"), {}, Reason.PROTECTED),
        (branch("develop"), {}, Reason.PROTECTED),
        (branch("development"), {}, Reason.PROTECTED),
        (branch("release/1.0"), {"protect_patterns": ("release/*",)}, Reason.PROTECTED),
        (branch("hotfix"), {"protect_patterns": ("hotfix",)}, Reason.PROTECTED),
        (branch(cfg_remote=(), cfg_merge=(), upstream_ref=""), {}, Reason.NO_UPSTREAM),
        (
            branch(cfg_remote=(".",), upstream_ref="refs/heads/main"),
            {},
            Reason.LOCAL_UPSTREAM,
        ),
        (
            branch(cfg_remote=("fork",), upstream_ref="refs/remotes/fork/x"),
            {},
            Reason.OTHER_REMOTE,
        ),
        (branch(cfg_remote=("origin",), cfg_merge=()), {}, Reason.AMBIGUOUS),
        (branch(cfg_remote=("origin", "fork")), {}, Reason.AMBIGUOUS),
        (branch(cfg_remote=("https://example.com/r.git",)), {}, Reason.AMBIGUOUS),
        (branch(upstream_ref=""), {}, Reason.AMBIGUOUS),
        (branch(upstream_ref="refs/remotes/fork/x"), {}, Reason.AMBIGUOUS),
        (branch("feature/active"), {}, Reason.ACTIVE),
        (branch(merged_base=None), {"base": None}, Reason.MERGE_UNKNOWN),
        (branch(merged_base=False), {}, Reason.UNMERGED),
        (branch(merged_head=False), {}, Reason.NOT_IN_HEAD),
    ],
)
def test_reasons(b, overrides, expected):
    d = classify_branch(state(b, **overrides), b)
    assert d.reason is expected
    assert not d.candidate and not d.potential


def test_other_remote_detail_names_the_remote():
    b = branch(cfg_remote=("fork",), upstream_ref="refs/remotes/fork/x")
    assert classify_branch(state(b), b).text == "Tracks another remote ('fork')"


def test_not_in_head_explains_how_to_fix():
    b = branch(merged_head=False)
    assert "update the current branch" in classify_branch(state(b), b).text


def test_first_match_wins():
    # A current branch that is also protected, unmerged and without upstream
    # reports the most fundamental reason.
    b = branch("main", cfg_remote=(), cfg_merge=(), merged_base=False)
    assert reason(b) is Reason.CURRENT
    b = branch("develop", merged_base=False)
    assert reason(b) is Reason.PROTECTED
    b = branch("wt", cfg_remote=())
    assert reason(b, worktree_branches={"refs/heads/wt": "/w"}) is Reason.WORKTREE


def test_protection_sources_are_unioned():
    patterns = ("release/*", "hotfix-*")
    for name in ("release/2", "hotfix-1", "main", "develop"):
        assert reason(
            branch(name), protect_patterns=patterns, head_ref=None, worktree_branches={}
        ) in (
            Reason.PROTECTED,
            Reason.DEFAULT,
        )
    assert reason(branch("feature/ok"), protect_patterns=patterns) is Reason.ELIGIBLE


def test_pattern_syntax_star_matches_slash_and_is_case_sensitive():
    assert reason(branch("team/a/b"), protect_patterns=("team*",)) is Reason.PROTECTED
    assert reason(branch("Release"), protect_patterns=("release",)) is Reason.ELIGIBLE
    assert reason(branch("v1"), protect_patterns=("v?",)) is Reason.PROTECTED
    assert reason(branch("v12"), protect_patterns=("v[0-9]",)) is Reason.ELIGIBLE


def test_unknown_base_yields_no_candidates():
    bs = [branch("a", merged_base=None), branch("b", merged_base=None)]
    decisions = classify(state(*bs, base=None))
    assert all(not d.candidate for d in decisions)


def test_detached_head_does_not_protect_by_current():
    b = branch()
    assert reason(b, head_ref=None) is Reason.ELIGIBLE


def test_classify_preserves_order():
    bs = [branch("a"), branch("b", merged_base=False)]
    assert [d.branch.name for d in classify(state(*bs))] == ["a", "b"]


def test_frozen_state_can_be_replaced():
    s = state(branch())
    assert replace(s, refreshed=False).refreshed is False


# ---- refspecs ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ref", "specs", "expected"),
    [
        ("refs/heads/main", ["+refs/heads/*:refs/remotes/origin/*"], ORIGIN + "main"),
        ("refs/heads/a/b", ["+refs/heads/*:refs/remotes/origin/*"], ORIGIN + "a/b"),
        ("refs/heads/topic", ["+refs/heads/main:refs/remotes/origin/main"], None),
        (
            "refs/heads/main",
            ["+refs/heads/main:refs/remotes/origin/main"],
            ORIGIN + "main",
        ),
        (
            "refs/heads/tmp/x",
            ["+refs/heads/*:refs/remotes/origin/*", "^refs/heads/tmp/*"],
            None,
        ),
    ],
)
def test_map_to_tracking_ref(ref, specs, expected):
    assert map_to_tracking_ref(ref, specs) == expected


@pytest.mark.parametrize(
    ("specs", "mirror", "problem"),
    [
        (["+refs/heads/*:refs/remotes/origin/*"], False, None),
        (["+refs/heads/*:refs/remotes/origin/*", "^refs/heads/x"], False, None),
        (["+refs/heads/*:refs/remotes/origin/*"], True, "mirror"),
        ([], False, "no fetch refspec"),
        (["refs/heads/main"], False, "no destination"),
        (["+refs/tags/*:refs/tags/*"], False, "writes outside"),
        (["+refs/heads/*:refs/remotes/other/*"], False, "writes outside"),
        (["+refs/heads/*:refs/remotes/origin-x/*"], False, "writes outside"),
    ],
)
def test_refresh_config_problem(specs, mirror, problem):
    result = refresh_config_problem("origin", specs, mirror)
    if problem is None:
        assert result is None
    else:
        assert result is not None
        assert problem in result
