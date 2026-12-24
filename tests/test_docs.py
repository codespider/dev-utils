"""Documentation contracts for README.md and the guides under docs/.

These tests check what the documentation promises (files, links, anchors,
commands, options, exit codes, warnings, installation commands), not its
wording or layout. They are offline and use only the standard library and
the project's own CLI definitions.
"""

from __future__ import annotations

import re
import shlex
import subprocess
import tomllib
from collections import Counter
from pathlib import Path

import click
import pytest
from conftest import CHECKOUT
from helpers import require_tool

import jwt_util
from git_branch_cleanup import cli as branch_cleanup_cli
from git_branch_cleanup import core as branch_cleanup_core
from repo_organizer import cli as repo_cli

README = CHECKOUT / "README.md"
DOCS = CHECKOUT / "docs"
GUIDES = {
    "repo": DOCS / "repo.md",
    "git-branch-cleanup": DOCS / "git-branch-cleanup.md",
    "jwt-decode": DOCS / "jwt-decode.md",
}
DEVELOPMENT = DOCS / "development.md"
REQUIRED_DOCS = [README, *GUIDES.values(), DEVELOPMENT]
DOC_FILES = [README, *sorted(DOCS.glob("*.md"))]

PROJECT = tomllib.loads((CHECKOUT / "pyproject.toml").read_text())["project"]
SCRIPTS: dict[str, str] = PROJECT["scripts"]
DISTRIBUTION = PROJECT["name"]
REPOSITORY_URL = "https://github.com/codespider/dev-utils.git"

COMMANDS: dict[str, click.Command] = {
    "repo": repo_cli.main,
    "git-branch-cleanup": branch_cleanup_cli.main,
    "jwt-decode": jwt_util.cli,
}
EXIT_CODES = {
    "repo": {"0", "1", "2", "130"},
    "git-branch-cleanup": {"0", "1", "2", "130"},
    "jwt-decode": {"0", "1", "2"},
}

FENCE = re.compile(r"^```([\w-]*)[^\n]*\n(.*?)^```[ \t]*$", re.M | re.S)
INLINE_CODE = re.compile(r"`[^`\n]*`")
# Inline links and images; the target ends at whitespace or ")".
LINK = re.compile(r"!?\[[^\]\n]*\]\(([^)\s]+)\)")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t#]*$", re.M)
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")
SHELL_LANGS = {"bash", "sh"}


def rel(path: Path) -> str:
    return path.relative_to(CHECKOUT).as_posix()


def flat(text: str) -> str:
    """Text with all whitespace runs collapsed, so line wrapping never matters."""
    return " ".join(text.split())


def without_fences(text: str) -> str:
    return FENCE.sub("", text)


def prose(text: str) -> str:
    """Text outside fenced blocks and inline code spans."""
    return INLINE_CODE.sub("", without_fences(text))


def code_blocks(text: str, langs: set[str]) -> list[str]:
    return [body for lang, body in FENCE.findall(text) if lang in langs]


def section(text: str, title: str) -> str:
    """The body of the level-2 section `title`, up to the next level-2 heading."""
    match = re.search(rf"^## {re.escape(title)}[ \t]*$", text, re.M)
    assert match, f"missing section: ## {title}"
    rest = text[match.end() :]
    following = re.search(r"^## ", rest, re.M)
    return rest[: following.start()] if following else rest


def github_anchor(heading: str) -> str:
    """GitHub's heading anchor: lower-case, punctuation dropped, spaces to '-'."""
    text = INLINE_CODE.sub(lambda m: m.group(0).strip("`"), heading)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)  # link text only
    text = re.sub(r"[^\w\- ]", "", text.strip().lower())
    return text.replace(" ", "-")


def anchors(path: Path) -> set[str]:
    seen: Counter[str] = Counter()
    result = set()
    for _, title in HEADING.findall(without_fences(path.read_text())):
        slug = github_anchor(title)
        result.add(slug if not seen[slug] else f"{slug}-{seen[slug]}")
        seen[slug] += 1
    return result


def relative_links(path: Path) -> list[str]:
    text = prose(path.read_text())
    return [t for t in LINK.findall(text) if not SCHEME.match(t)]


# Repository trees that the source distribution does not ship. Links into them
# are checked only when the tree is present (in a Git checkout).
NOT_IN_SDIST = (".github",)


def link_problems(path: Path, root: Path = CHECKOUT) -> list[str]:
    problems = []
    for target in relative_links(path):
        file_part, _, fragment = target.partition("#")
        dest = (path.parent / file_part).resolve() if file_part else path
        where = f"{path.relative_to(root).as_posix()}: {target}"
        if not dest.is_relative_to(root):
            problems.append(f"{where} leaves the repository")
        elif (
            dest.relative_to(root).parts[0] in NOT_IN_SDIST
            and not (root / dest.relative_to(root).parts[0]).exists()
        ):
            continue
        elif not dest.exists():
            problems.append(f"{where} points to a missing file")
        elif fragment and dest.suffix == ".md" and fragment not in anchors(dest):
            problems.append(f"{where} has no matching heading anchor")
    return problems


def shell_commands(text: str) -> list[list[str]]:
    """Each documented invocation of an installed command, as argv."""
    found = []
    for block in code_blocks(text, SHELL_LANGS):
        for line in block.replace("\\\n", " ").splitlines():
            try:
                words = shlex.split(line, comments=True)
            except ValueError:
                continue
            segment: list[str] = []
            for word in [*words, "|"]:
                if word in {"|", "||", "&&", ";", "<", ">"}:
                    while segment and re.match(r"^[A-Z_][A-Z0-9_]*=", segment[0]):
                        segment.pop(0)  # VAR=value prefixes
                    if segment and segment[0] in COMMANDS:
                        found.append(segment)
                    segment = [] if word != "<" and word != ">" else ["<redirect>"]
                else:
                    segment.append(word)
    return found


def check_invocation(argv: list[str]) -> list[str]:
    """Unknown subcommands or long options in a documented invocation."""
    command = COMMANDS[argv[0]]
    problems = []
    args = iter(argv[1:])
    for arg in args:
        if arg.startswith("--"):
            name = arg.split("=", 1)[0]
            option = next(
                (
                    p
                    for p in command.params
                    if isinstance(p, click.Option)
                    and name in (*p.opts, *p.secondary_opts)
                ),
                None,
            )
            if option is None:
                problems.append(f"{shlex.join(argv)}: unknown option {name}")
            elif not option.is_flag and "=" not in arg:
                next(args, None)  # the option's value
        elif isinstance(command, click.Group) and arg in command.commands:
            command = command.commands[arg]
        elif isinstance(command, click.Group) and not arg.startswith("-"):
            problems.append(f"{shlex.join(argv)}: unknown subcommand {arg}")
    return problems


# --- Files, structure and links ---------------------------------------------


def test_required_documentation_exists():
    missing = [rel(p) for p in REQUIRED_DOCS if not p.is_file()]
    assert not missing


def test_readme_sections():
    titles = {t for level, t in HEADING.findall(README.read_text()) if level == "##"}
    required = {"Tools", "Installation", "Quick Start", "Documentation"}
    required |= {"Development", "License"}
    assert required <= titles, sorted(required - titles)


@pytest.mark.parametrize("path", DOC_FILES, ids=rel)
def test_relative_links_resolve(path):
    assert not link_problems(path)


def test_link_checker_detects_problems(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "repo.md").write_text(GUIDES["repo"].read_text())
    probe = docs / "probe.md"
    probe.write_text(
        "[a](missing.md) [b](repo.md#no-such-heading) [c](repo.md#repository-root)"
        " [d](../../outside.md) `[e](inline.md)`\n"
    )
    problems = link_problems(probe, root=tmp_path)
    assert len(problems) == 3, problems
    assert any("missing.md" in p for p in problems)
    assert any("no-such-heading" in p for p in problems)
    assert any("outside.md" in p for p in problems)


def test_github_anchor_rules():
    assert github_anchor("Shell navigation (`rcd`)") == "shell-navigation-rcd"
    assert github_anchor("`repo pull`") == "repo-pull"
    assert github_anchor("Inspection, verification and authorisation") == (
        "inspection-verification-and-authorisation"
    )
    assert github_anchor("Git 2.36 or newer") == "git-236-or-newer"


def test_ci_badge():
    text = README.read_text()
    head = text[: text.index("\n## ")]
    assert head.count("badge.svg") == 1
    assert text.count("badge.svg") == 1
    assert (
        "(https://github.com/codespider/dev-utils/actions/workflows/ci.yml/"
        "badge.svg?branch=main)"
    ) in head
    assert "](https://github.com/codespider/dev-utils/actions/workflows/ci.yml" in head


def test_tools_table_lists_every_installed_command():
    rows = [
        line
        for line in section(README.read_text(), "Tools").splitlines()
        if line.startswith("| `")
    ]
    names = re.findall(r"^\| `([^`]+)` \|", "\n".join(rows), re.M)
    assert len(names) == len(rows), rows
    assert sorted(names) == sorted(SCRIPTS)
    for name, row in zip(names, rows, strict=True):
        targets = LINK.findall(row)
        assert targets == [rel(GUIDES[name])], row


def test_readme_links_to_every_guide():
    targets = set(relative_links(README))
    for guide in [*GUIDES.values(), DEVELOPMENT]:
        assert rel(guide) in targets, rel(guide)


@pytest.mark.parametrize("path", sorted(DOCS.glob("*.md")), ids=rel)
def test_guides_link_back_to_readme(path):
    assert any(t.split("#")[0] == "../README.md" for t in relative_links(path))


# --- Installation -------------------------------------------------------------


def test_installation_commands():
    install = section(README.read_text(), "Installation")
    assert f"uv tool install --python 3.14 git+{REPOSITORY_URL}@main" in install
    assert f"uv tool upgrade {DISTRIBUTION}" in install
    assert f"uv tool uninstall {DISTRIBUTION}" in install
    assert "https://docs.astral.sh/uv/" in install


def test_tool_install_documented_in_one_place_each():
    readme = README.read_text()
    outside_install = readme.replace(section(readme, "Installation"), "")
    assert "uv tool install" not in outside_install
    for path in GUIDES.values():
        for block in code_blocks(path.read_text(), SHELL_LANGS):
            assert "uv tool install" not in block, rel(path)


@pytest.mark.parametrize("path", DOC_FILES, ids=rel)
def test_no_other_installers_advertised(path):
    text = path.read_text().lower()
    for word in ("pipx", "pip install", "sudo", "pypi", "poetry", "brew install"):
        assert word not in text, f"{rel(path)} mentions {word!r}"


# --- Commands, options and examples -----------------------------------------


def test_documented_invocations_exist():
    invocations = [
        argv for path in DOC_FILES for argv in shell_commands(path.read_text())
    ]
    assert {argv[0] for argv in invocations} == set(COMMANDS)
    problems = [p for argv in invocations for p in check_invocation(argv)]
    assert not problems


def test_invocation_checker_detects_problems():
    assert check_invocation(["repo", "pull", "--force"])
    assert check_invocation(["repo", "fetch"])
    assert check_invocation(["jwt-decode", "--verify-all"])
    assert not check_invocation(["repo", "--root", "x", "pull", "--dry-run"])
    assert not check_invocation(["jwt-decode", "--iss", "a", "--file", "t"])


def test_quick_start_is_read_only_and_offline():
    quick = section(README.read_text(), "Quick Start")
    invocations = shell_commands(quick)
    assert {argv[0] for argv in invocations} == set(COMMANDS)
    for argv in invocations:
        line = shlex.join(argv)
        assert "clone" not in argv, line
        assert "pull" not in argv or "--dry-run" in argv, line
        for flag in ("--refresh", "--apply", "--verify", "--jwks"):
            assert flag not in argv, line
    assert re.search(r"not\W+verify the signature", flat(quick))


@pytest.mark.parametrize(
    "path",
    [p for p in DOC_FILES if code_blocks(p.read_text(), SHELL_LANGS)],
    ids=rel,
)
def test_shell_blocks_are_valid_bash(path):
    bash = require_tool("bash", required_in_ci=True)
    for block in code_blocks(path.read_text(), SHELL_LANGS):
        result = subprocess.run(
            [bash, "-n"], input=block, capture_output=True, text=True, check=False
        )
        assert result.returncode == 0, f"{rel(path)}:\n{block}\n{result.stderr}"


@pytest.mark.parametrize("name", sorted(GUIDES))
def test_exit_status_tables(name):
    table = section(GUIDES[name].read_text(), "Exit status")
    codes = set(re.findall(r"^\| (\d+) \|", table, re.M))
    assert codes == EXIT_CODES[name]


# --- Safety warnings and references -----------------------------------------


def test_jwt_guide_warnings():
    text = flat(GUIDES["jwt-decode"].read_text())
    assert jwt_util.WARNING_UNVERIFIED in text
    assert "JWT_DECODE_DEBUG" in text and "sensitive" in text
    assert "shell history" in text
    assert "Inspection establishes nothing" in text
    assert "https://idp.example.invalid/" in text


def test_repo_guide_warnings():
    text = flat(GUIDES["repo"].read_text())
    assert "hooks" in text.lower() and "trust" in text
    assert "--dry-run" in text and "does not contact" in text


def test_branch_cleanup_guide_contracts():
    text = flat(GUIDES["git-branch-cleanup"].read_text())
    assert "git branch -d" in text
    for name in branch_cleanup_core.BUILTIN_PROTECTED:
        assert f"`{name}`" in text, name
    assert "cannot establish ancestry" in text
    assert "always kept" not in text


@pytest.mark.parametrize("path", DOC_FILES, ids=rel)
def test_no_stale_predecessor_link(path):
    assert "github.com/codespider/scripts" not in path.read_text()


def test_predecessor_reference():
    text = flat(GUIDES["repo"].read_text())
    assert "https://github.com/old-repos/scripts" in text
    assert "`4c51609`" in text


@pytest.mark.parametrize("path", DOC_FILES, ids=rel)
def test_no_token_like_strings(path):
    assert not re.search(r"eyJ[A-Za-z0-9_-]{10,}\.", path.read_text())
