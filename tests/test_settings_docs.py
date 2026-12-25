"""The ``repo settings`` guide stays consistent with the implementation."""

from __future__ import annotations

import re
import tomllib

from conftest import CHECKOUT
from test_docs import code_blocks, section

from repo_organizer.settings import config

GUIDE = CHECKOUT / "docs" / "repo-settings.md"


def test_toml_examples_are_valid_configuration():
    blocks = code_blocks(GUIDE.read_text(), {"toml"})
    assert len(blocks) >= 2
    for block in blocks:
        config.parse(tomllib.loads(block))


def test_every_supported_setting_is_documented():
    text = section(GUIDE.read_text(), "Supported settings")
    for name in config.SETTINGS:
        assert f"`{name}`" in text, name
    assert "has_discussions" in text  # documented as unsupported


def test_exit_status_table():
    table = section(GUIDE.read_text(), "Exit status")
    assert set(re.findall(r"^\| (\d+) \|", table, re.M)) == {"0", "1", "2", "3", "130"}


def test_baseline_is_documented():
    text = section(GUIDE.read_text(), "Built-in baseline")
    assert "delete_branch_on_merge" in text
    assert dict(config.BASELINE) == {"delete_branch_on_merge": True}
