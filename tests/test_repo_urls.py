"""Clone URL parsing (independently written; legacy forms re-created from the spec)."""

from __future__ import annotations

import pytest

from repo_organizer.urls import MAX_NAMESPACE_SEGMENTS, InvalidURL, parse


@pytest.mark.parametrize(
    "url",
    [
        # The three forms the 2019 organizer accepted (behavioural compatibility).
        "git@github.com:codespider/Dockerfiles.git",
        "https://github.com/codespider/Dockerfiles.git",
        "https://codespider@github.com/codespider/Dockerfiles.git",
    ],
)
def test_legacy_forms(url):
    src = parse(url)
    assert (src.host, src.namespace, src.name) == (
        "github.com",
        ("codespider",),
        "Dockerfiles",
    )


@pytest.mark.parametrize(
    ("url", "host", "namespace", "name"),
    [
        (
            "https://github.com/codespider/dev-utils",
            "github.com",
            ("codespider",),
            "dev-utils",
        ),
        (
            "https://github.com/codespider/dev-utils/",
            "github.com",
            ("codespider",),
            "dev-utils",
        ),
        (
            "ssh://git@github.com/codespider/dev-utils.git",
            "github.com",
            ("codespider",),
            "dev-utils",
        ),
        (
            "ssh://git@git.example.com:2222/team/dev-utils.git",
            "git.example.com",
            ("team",),
            "dev-utils",
        ),
        ("ssh://host.example/team/x", "host.example", ("team",), "x"),
        ("https://GitHub.COM/Org/Repo.git", "github.com", ("Org",), "Repo"),
        (
            "https://gitlab.com/group/sub/team/project.git",
            "gitlab.com",
            ("group", "sub", "team"),
            "project",
        ),
        ("git@git.example.com:project.git", "git.example.com", (), "project"),
        ("host.example:/srv/git/proj.git", "host.example", ("srv", "git"), "proj"),
        ("https://10.0.0.5:8443/a/b.git", "10.0.0.5", ("a",), "b"),
        ("https://github.com/a/my.repo.git", "github.com", ("a",), "my.repo"),
    ],
)
def test_supported_forms(url, host, namespace, name):
    src = parse(url)
    assert (src.host, src.namespace, src.name) == (host, namespace, name)
    assert src.url == url


@pytest.mark.parametrize(
    ("url", "fragment"),
    [
        ("--upload-pack=touch_pwned", "must not start with '-'"),
        ("-oProxyCommand=x:a/b", "must not start with '-'"),
        ("http://example.com/a/b.git", "'http' scheme"),
        ("git://example.com/a/b.git", "'git' scheme"),
        ("file:///tmp/x.git", "'file' scheme"),
        ("ext::sh -c touch% pwned", "transport syntax"),
        ("https://user:s3cret@github.com/a/b.git", "credential helper"),
        ("https://github.com/a/b.git?x=1", "query"),
        ("https://github.com/a/b.git#frag", "fragment"),
        ("https://github.com/../../etc/x.git", "'..'"),
        ("https://github.com/./x.git", "'.'"),
        ("https://github.com/a//b.git", "empty segment"),
        ("ssh://host.example/~user/repo.git", "'~user'"),
        ("https://github.com/a%2Fb/c.git", "'%'"),
        ("https://github.com/a\\b/c.git", "backslash"),
        ("https://github.com/a/b\x07.git", "control"),
        ("https://gitlab.com/a/b/c/d/e.git", "namespaces deeper"),
        ("https://bad_host/a/b.git", "valid host"),
        ("https://[::1]/a/b.git", "IPv6"),
        ("https://github.com:notaport/a/b.git", "port"),
        ("https://github.com", "no repository path"),
        ("https://github.com/a/.git", "empty segment"),
        ("not a url", "recognised"),
        ("", "control"),
    ],
)
def test_rejections(url, fragment):
    with pytest.raises(InvalidURL) as exc:
        parse(url)
    assert fragment in str(exc.value)
    assert "s3cret" not in str(exc.value)


def test_namespace_limit_constant():
    assert MAX_NAMESPACE_SEGMENTS == 3
