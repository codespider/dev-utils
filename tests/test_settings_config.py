"""TOML configuration: semantics and strict validation (no GitHub involved)."""

from __future__ import annotations

import pytest

from repo_organizer.errors import UsageProblem
from repo_organizer.settings import config


def write(tmp_path, text):
    path = tmp_path / "settings.toml"
    path.write_text(text)
    return str(path)


def test_no_file_uses_packaged_policy():
    cfg = config.load(None)
    assert cfg.desired("o/r")["delete_branch_on_merge"]
    assert not cfg.desired("o/r")["has_wiki"]
    assert cfg.policy("o/r")["required_checks"][0]["context"] == "CI result"
    assert all(cfg.safeguards("o/r")[key] for key in config.SECURITY_KEYS)


def test_file_manages_only_what_it_names(tmp_path):
    cfg = config.load(write(tmp_path, "version = 1\n[repository]\nhas_wiki = false\n"))
    assert cfg.desired("o/r") == {"has_wiki": False}


def test_baseline_opt_in(tmp_path):
    cfg = config.load(
        write(
            tmp_path, "version = 1\nbaseline = true\n[repository]\nhas_wiki = false\n"
        )
    )
    assert cfg.desired("o/r") == {"delete_branch_on_merge": True, "has_wiki": False}


def test_explicit_false_overrides_baseline(tmp_path):
    text = (
        "version = 1\nbaseline = true\n[repository]\ndelete_branch_on_merge = false\n"
    )
    assert config.load(write(tmp_path, text)).desired("o/r") == {
        "delete_branch_on_merge": False
    }


def test_overrides_merge_key_by_key_case_insensitively(tmp_path):
    text = """
version = 1
[repository]
has_wiki = false
has_projects = false
[overrides."Owner/Repo".repository]
has_projects = true
"""
    cfg = config.load(write(tmp_path, text))
    assert cfg.desired("owner/repo") == {"has_wiki": False, "has_projects": True}
    assert cfg.desired("owner/other") == {"has_wiki": False, "has_projects": False}


@pytest.mark.parametrize(
    ("text", "needle"),
    [
        ("", "version"),
        ("version = 2\n", "version"),
        ("version = true\n", "version"),
        ('version = "1"\n', "version"),
        ("version = 1\nbaseline = 1\n", "baseline"),
        ("version = 1\nextra = 1\n", "`extra`"),
        ("version = 1\n[repository]\nhas_wikis = false\n", "repository.has_wikis"),
        ('version = 1\n[repository]\nhas_wiki = "no"\n', "repository.has_wiki"),
        ("version = 1\n[repository]\nhas_wiki = 0\n", "repository.has_wiki"),
        ("version = 1\n[repository]\nhas_discussions = true\n", "has_discussions"),
        ("version = 1\n[protection]\nmode = 'bad'\n", "protection.mode"),
        ('version = 1\n[overrides."o/r".protection]\nmode = "x"\n', "protection"),
        ('version = 1\n[overrides."bad".repository]\nhas_wiki = true\n', "OWNER/REPO"),
        ('version = 1\n[overrides."o/r".other]\nx = 1\n', "other"),
        (
            (
                'version = 1\n[overrides."o/r".repository]\nhas_wiki = true\n'
                '[overrides."O/R".repository]\nhas_wiki = false\n'
            ),
            "two overrides",
        ),
        ("version = 1\nversion = 1\n", "Invalid TOML"),
        ("version = 1\n[repository\n", "Invalid TOML"),
    ],
)
def test_invalid_configuration(tmp_path, text, needle):
    with pytest.raises(UsageProblem, match=needle):
        config.load(write(tmp_path, text))


def test_missing_and_binary_files(tmp_path):
    with pytest.raises(UsageProblem, match="Cannot read"):
        config.load(str(tmp_path / "nope.toml"))
    binary = tmp_path / "b.toml"
    binary.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(UsageProblem):
        config.load(str(binary))
