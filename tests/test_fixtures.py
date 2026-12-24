from pathlib import Path

import pytest
from conftest import CHECKOUT, guard
from helpers import ci_mode, env_flag, require_tool


def test_repositories_live_under_temp_root(repo, tmp_path):
    assert repo.path.resolve().is_relative_to(tmp_path.resolve())
    assert repo.remote is not None
    assert repo.remote.resolve().is_relative_to(tmp_path.resolve())
    assert not repo.path.resolve().is_relative_to(CHECKOUT)


def test_guard_rejects_the_checkout():
    with pytest.raises(RuntimeError):
        guard(CHECKOUT)
    with pytest.raises(RuntimeError):
        guard(CHECKOUT / "src")


def test_guard_rejects_paths_outside_temp_root():
    with pytest.raises(RuntimeError):
        guard(CHECKOUT.parent)
    with pytest.raises(RuntimeError):
        guard(Path("/"))


def test_git_is_isolated_from_user_config(repo):
    assert repo.git("config", "user.email").strip() == "test@example.invalid"
    assert Path.cwd().resolve() != CHECKOUT


# ---- external tool requirements ---------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, False),
        ("", False),
        ("false", False),
        ("FALSE", False),
        (" False ", False),
        ("0", False),
        ("true", True),
        ("1", True),
        ("yes", True),
    ],
)
def test_ci_mode(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("CI", raising=False)
    else:
        monkeypatch.setenv("CI", value)
    assert ci_mode() is expected


@pytest.fixture
def empty_path(tmp_path, monkeypatch):
    """A PATH containing one executable tool, ``present``, and nothing else."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    tool = bin_dir / "present"
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))
    return tool


@pytest.mark.parametrize("ci", ["true", "false"])
@pytest.mark.parametrize("required_in_ci", [True, False])
def test_require_tool_found(empty_path, monkeypatch, ci, required_in_ci):
    monkeypatch.setenv("CI", ci)
    assert require_tool("present", required_in_ci=required_in_ci) == str(empty_path)


@pytest.mark.parametrize("ci", [None, "", "false", "0"])
def test_require_tool_missing_outside_ci_skips(empty_path, monkeypatch, ci):
    if ci is None:
        monkeypatch.delenv("CI", raising=False)
    else:
        monkeypatch.setenv("CI", ci)
    with pytest.raises(pytest.skip.Exception, match="absent is not installed"):
        require_tool("absent", required_in_ci=True)


def test_require_tool_missing_required_in_ci_fails(empty_path, monkeypatch):
    monkeypatch.setenv("CI", "true")
    with pytest.raises(pytest.fail.Exception, match="absent is required in CI"):
        require_tool("absent", required_in_ci=True)


def test_require_tool_missing_optional_in_ci_skips(empty_path, monkeypatch):
    monkeypatch.setenv("CI", "true")
    with pytest.raises(pytest.skip.Exception, match="absent is not installed"):
        require_tool("absent", required_in_ci=False)


@pytest.mark.parametrize("ci", [None, "false", "true"])
def test_require_tool_missing_explicitly_requested_fails(empty_path, monkeypatch, ci):
    if ci is None:
        monkeypatch.delenv("CI", raising=False)
    else:
        monkeypatch.setenv("CI", ci)
    with pytest.raises(pytest.fail.Exception, match="absent was explicitly requested"):
        require_tool("absent", required_in_ci=False, required=True)


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, False), ("", False), ("0", False), ("False", False), ("true", True)],
)
def test_env_flag(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("DEV_UTILS_TEST_FLAG", raising=False)
    else:
        monkeypatch.setenv("DEV_UTILS_TEST_FLAG", value)
    assert env_flag("DEV_UTILS_TEST_FLAG") is expected
