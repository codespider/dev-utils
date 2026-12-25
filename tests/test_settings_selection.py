"""Target selection and discovery."""

from __future__ import annotations

import pytest
from settings_support import Script

from repo_organizer.errors import UsageProblem
from repo_organizer.settings import github, service


@pytest.fixture
def gh(monkeypatch):
    script = Script()
    monkeypatch.setattr(github, "request", script)
    return script


def select(*repos, owner=None, all_repos=False, exclude=(), include_forks=False):
    return service.parse_selection(
        tuple(repos),
        owner=owner,
        all_repos=all_repos,
        exclude=tuple(exclude),
        include_forks=include_forks,
    )


def test_multiple_owners_sorted_and_deduplicated_case_insensitively():
    sel = select("b/y", "A/x", "a/X", "B/Y")
    assert sel.explicit == ("A/x", "b/y")


def test_owner_shorthand_and_matching_full_names():
    assert select("x", "y", "o/z", owner="o").explicit == ("o/x", "o/y", "o/z")
    assert select("X", "o/x", owner="O").explicit == ("O/X",)


@pytest.mark.parametrize(
    ("args", "kwargs"),
    [
        ((), {}),
        ((), {"owner": "o"}),
        (("o/r",), {"all_repos": True}),
        (("o/r",), {"exclude": ("x",)}),
        (("o/r",), {"include_forks": True}),
        (("r",), {}),
        (("b/x",), {"owner": "a"}),
        (("owner",), {}),
        (("a/b/c",), {}),
        (("a/..",), {}),
        (("a/b?x=1",), {}),
        (("https://github.com/a/b",), {}),
        ((), {"all_repos": True, "owner": "bad owner"}),
        ((), {"all_repos": True, "exclude": ("a/b/c",)}),
    ],
)
def test_invalid_or_ambiguous_selection(args, kwargs):
    with pytest.raises(UsageProblem):
        select(*args, **kwargs)


def test_explicit_resolution_makes_no_request(gh):
    assert service.resolve(select("a/x", "b/y")).names == ["a/x", "b/y"]
    assert gh.calls == []


def repos(owner, n, flags=None):
    flags = flags or {}
    return [
        {
            "full_name": f"{owner}/r{i:03}",
            "archived": False,
            "fork": False,
            **flags.get(i, {}),
        }
        for i in range(n)
    ]


def test_discovery_filters_and_reports(gh):
    items = repos("o", 250)
    items[3]["archived"] = True
    items[4]["fork"] = True
    gh.expect("GET", "user", {"login": "me"})
    gh.expect("GET", "users/o", {"type": "Organization"})
    gh.expect("GET", "orgs/o/repos?type=all&per_page=100", items)
    sel = select(all_repos=True, owner="o", exclude=("o/R005", "r006"))
    resolved = service.resolve(sel)
    gh.assert_done()
    assert len(resolved.names) == 250 - 4
    assert resolved.names == sorted(resolved.names)
    reasons = dict(resolved.not_selected)
    assert reasons == {
        "o/r003": "archived",
        "o/r004": "fork (use --include-forks)",
        "o/r005": "excluded",
        "o/r006": "excluded",
    }


def test_include_forks(gh):
    items = repos("me", 2, {1: {"fork": True}})
    gh.expect("GET", "user", {"login": "Me"})
    gh.expect("GET", "user/repos?affiliation=owner&per_page=100", items)
    resolved = service.resolve(select(all_repos=True, include_forks=True))
    assert resolved.names == ["me/r000", "me/r001"]
    assert resolved.not_selected == []


def test_all_defaults_to_the_authenticated_user_only(gh):
    gh.expect("GET", "user", {"login": "me"})
    gh.expect(
        "GET",
        "user/repos?affiliation=owner&per_page=100",
        [*repos("me", 1), {"full_name": "someorg/x", "archived": False, "fork": False}],
    )
    resolved = service.resolve(select(all_repos=True))
    assert resolved.names == ["me/r000"]
    assert resolved.not_selected == [("someorg/x", "owned by someone other than me")]


def test_other_users_list_public_only_with_warning(gh):
    gh.expect("GET", "user", {"login": "me"})
    gh.expect("GET", "users/bob", {"type": "User"})
    gh.expect("GET", "users/bob/repos?per_page=100", repos("bob", 1))
    resolved = service.resolve(
        select(all_repos=True, owner="bob", exclude=("nothing",))
    )
    assert any("public" in w for w in resolved.warnings)
    assert any("nothing" in w for w in resolved.warnings)
