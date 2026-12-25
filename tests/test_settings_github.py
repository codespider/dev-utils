"""The ``gh api`` subprocess layer, exercised with a fake ``gh`` executable."""

from __future__ import annotations

import json
import stat
import sys

import pytest

from repo_organizer.settings import github

SCRIPT = """#!{python}
import json, os, sys
with open(os.environ["FAKE_GH_LOG"], "a") as log:
    log.write(json.dumps({{"argv": sys.argv[1:], "stdin": sys.stdin.read()}}) + "\\n")
scenario = json.load(open(os.environ["FAKE_GH_SCENARIO"]))
sys.stdout.write(scenario.get("stdout", ""))
sys.stderr.write(scenario.get("stderr", ""))
sys.exit(scenario.get("code", 0))
"""


@pytest.fixture
def fake_gh(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    exe = bin_dir / "gh"
    exe.write_text(SCRIPT.format(python=sys.executable))
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "gh.log"
    scenario = tmp_path / "scenario.json"
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setenv("FAKE_GH_LOG", str(log))
    monkeypatch.setenv("FAKE_GH_SCENARIO", str(scenario))

    def set_scenario(**kw):
        scenario.write_text(json.dumps(kw))

    def calls():
        return [json.loads(line) for line in log.read_text().splitlines()]

    set_scenario.calls = calls  # type: ignore[attr-defined]
    return set_scenario


def http(status: int, body: str, **headers: str) -> str:
    lines = [f"HTTP/2.0 {status} X"] + [f"{k}: {v}" for k, v in headers.items()]
    return "\r\n".join(lines) + "\r\n\r\n" + body


def test_get_uses_argument_list_and_parses_json(fake_gh):
    fake_gh(stdout=http(200, '{"id": 1}'))
    assert github.request("GET", "repos/o/r") == {"id": 1}
    (call,) = fake_gh.calls()
    assert call["argv"][:2] == ["api", "--hostname"]
    assert "github.com" in call["argv"]
    assert call["argv"][-1] == "repos/o/r"
    assert call["stdin"] == ""


def test_patch_sends_body_on_stdin(fake_gh):
    fake_gh(stdout=http(200, "{}"))
    github.request("PATCH", "repos/o/r", body={"has_wiki": False})
    (call,) = fake_gh.calls()
    assert json.loads(call["stdin"]) == {"has_wiki": False}
    assert ["--input", "-"] == call["argv"][call["argv"].index("--input") :][:2]
    assert "has_wiki" not in " ".join(call["argv"])


def test_pagination_flattens_pages(fake_gh):
    pages = [[{"n": i} for i in range(100)], [{"n": i} for i in range(100, 250)]]
    fake_gh(stdout=json.dumps(pages))
    items = github.request("GET", "user/repos?per_page=100", paginate=True)
    assert [i["n"] for i in items] == list(range(250))
    assert "--slurp" in fake_gh.calls()[0]["argv"]


@pytest.mark.parametrize(
    ("status", "headers", "kind"),
    [
        (401, {}, "not-authenticated"),
        (404, {}, "not-found"),
        (422, {}, "validation"),
        (403, {}, "permission"),
        (
            403,
            {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1893456000"},
            "rate-limited",
        ),
        (403, {"retry-after": "30"}, "rate-limited"),
        (429, {}, "rate-limited"),
        (503, {}, "transient"),
    ],
)
def test_http_errors_are_classified(fake_gh, status, headers, kind):
    fake_gh(stdout=http(status, '{"message": "boom"}', **headers), code=1)
    with pytest.raises(github.GitHubError) as info:
        github.request("GET", "repos/o/r")
    assert info.value.kind == kind
    assert info.value.fatal == (kind in {"not-authenticated", "rate-limited"})


def test_rate_limit_message_includes_reset(fake_gh):
    fake_gh(
        stdout=http(
            403,
            "{}",
            **{"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1893456000"},
        ),
        code=1,
    )
    with pytest.raises(github.GitHubError, match="2030-01-01"):
        github.request("GET", "repos/o/r")


def test_403_does_not_claim_a_plan_limit(fake_gh):
    fake_gh(stdout=http(403, '{"message": "Resource not accessible"}'), code=1)
    with pytest.raises(github.GitHubError, match="not certain") as info:
        github.request("GET", "repos/o/r")
    assert "plan" not in str(info.value).lower()


def test_paginated_error_status_comes_from_stderr(fake_gh):
    fake_gh(stderr="gh: Not Found (HTTP 404)\n", code=1)
    with pytest.raises(github.GitHubError) as info:
        github.request("GET", "orgs/x/repos", paginate=True)
    assert info.value.kind == "not-found"


def test_not_logged_in(fake_gh):
    fake_gh(
        stderr="To get started with GitHub CLI, please run:  gh auth login\n", code=4
    )
    with pytest.raises(github.GitHubError, match="gh auth login") as info:
        github.request("GET", "user")
    assert info.value.kind == "not-authenticated"


def test_missing_gh(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(github.GitHubError, match="cli.github.com") as info:
        github.request("GET", "user")
    assert info.value.kind == "gh-missing"


@pytest.mark.parametrize("stdout", ["", "garbage", http(200, "<html>")])
def test_malformed_responses(fake_gh, stdout):
    fake_gh(stdout=stdout)
    with pytest.raises(github.GitHubError) as info:
        github.request("GET", "repos/o/r")
    assert info.value.kind == "malformed"


def test_malformed_paginated_shape(fake_gh):
    fake_gh(stdout='{"not": "a list"}')
    with pytest.raises(github.GitHubError):
        github.request("GET", "user/repos", paginate=True)


def test_network_failure_is_transient(fake_gh):
    fake_gh(stderr="error connecting to api.github.com\n", code=1)
    with pytest.raises(github.GitHubError) as info:
        github.request("GET", "repos/o/r")
    assert info.value.kind == "transient"
    assert not info.value.fatal


@pytest.mark.parametrize(
    "path", ["", "-x", "repos/o/r;ls", "repos/o r", "/repos/o/r", "repos/o/r\n"]
)
def test_unsafe_paths_are_refused(path):
    with pytest.raises(ValueError):
        github.request("GET", path)


def test_tokens_never_appear_in_errors(fake_gh):
    secret = "ghp_" + "a1B2c3D4e5F6g7H8i9J0"
    pat = "github_pat_" + "A1b2C3d4E5f6G7h8I9j0"
    fake_gh(
        stdout=http(
            500,
            json.dumps({"message": f"bad {secret} {pat} Authorization: Bearer xyz123"}),
        ),
        code=1,
    )
    with pytest.raises(github.GitHubError) as info:
        github.request("GET", "repos/o/r")
    text = str(info.value)
    assert secret not in text and pat not in text and "xyz123" not in text


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("o/r", True),
        ("Some-Owner/my.repo_1", True),
        ("o", False),
        ("a/b/c", False),
        ("a/..", False),
        ("a/b?x=1", False),
        ("-a/b", False),
        ("https://github.com/a/b", False),
        ("a/", False),
    ],
)
def test_full_name_validation(text, ok):
    if ok:
        github.parse_full_name(text)
    else:
        with pytest.raises(ValueError):
            github.parse_full_name(text)
