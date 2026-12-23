from pathlib import Path

import pytest
from conftest import CHECKOUT, guard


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
