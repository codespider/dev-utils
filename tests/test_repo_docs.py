"""The repository organizer guide (docs/repo.md) matches the implementation.

The `rcd` shell function is extracted verbatim from the guide and executed
under bash and zsh with a stub fzf, so the documented text is what is tested.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import CHECKOUT
from helpers import env_flag, require_tool
from organizer_support import init_repo

from repo_organizer import pull, status, urls

GUIDE_PATH = CHECKOUT / "docs" / "repo.md"
GUIDE = GUIDE_PATH.read_text()
RCD_BEGIN = "<!-- rcd:begin -->"

FZF_STUB = """#!/bin/sh
if [ -n "$FZF_EXIT" ]; then cat >/dev/null; exit "$FZF_EXIT"; fi
grep -F -- "$FZF_PICK" | head -n 1
"""


def rcd_function() -> str:
    block = GUIDE.split(RCD_BEGIN, 1)[1].split("<!-- rcd:end -->", 1)[0]
    match = re.search(r"```sh\n(.*?)```", block, re.S)
    assert match, "rcd block missing"
    return match.group(1)


@pytest.fixture
def shell_env(tmp_path, code_root):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    repo = bin_dir / "repo"
    repo.write_text(
        f'#!/bin/sh\nPYTHONPATH="{CHECKOUT / "src"}" exec "{sys.executable}" '
        '-m repo_organizer "$@"\n'
    )
    repo.chmod(0o755)
    fzf_dir = tmp_path / "fzfbin"
    fzf_dir.mkdir()
    fzf = fzf_dir / "fzf"
    fzf.write_text(FZF_STUB)
    fzf.chmod(0o755)
    env = {
        "HOME": os.environ["HOME"],
        "REPO_HOME": str(code_root),
        "PATH": f"{bin_dir}:{fzf_dir}:/usr/bin:/bin",
    }
    return env, bin_dir


# Every shell case is always collected; a missing shell is decided at run time.
SHELLS = ("bash", "zsh")


REQUIRE_ZSH = "DEV_UTILS_REQUIRE_ZSH"


def shell_path(shell: str) -> str:
    """Bash is required in CI everywhere, zsh in CI only on macOS (it ships there).

    Setting DEV_UTILS_REQUIRE_ZSH (as the designated Linux CI job does) makes
    zsh required on any platform, in or out of CI. Otherwise a missing shell
    is reported as a skip.
    """
    return require_tool(
        shell,
        required_in_ci=shell == "bash" or sys.platform == "darwin",
        required=shell == "zsh" and env_flag(REQUIRE_ZSH),
    )


def run_rcd(shell: str, env: dict, start: Path, extra: dict | None = None):
    path = shell_path(shell)
    probe = 'rcd\nrc=$?\necho "PWD=$PWD"\necho "STATUS=$rc"\n'
    script = f'{rcd_function()}\ncd "{start}"\n{probe}'
    if shell == "bash":
        argv = [path, "--noprofile", "--norc", "-c", script]
    else:
        argv = [path, "-f", "-c", script]
    proc = subprocess.run(
        argv, env={**env, **(extra or {})}, capture_output=True, text=True
    )
    out = dict(line.split("=", 1) for line in proc.stdout.splitlines() if "=" in line)
    return out, proc.stderr


@pytest.mark.parametrize("shell", SHELLS)
def test_rcd_changes_directory(shell, shell_env, code_root, tmp_path):
    env, _ = shell_env
    target = init_repo(code_root / "my repo")
    init_repo(code_root / "other")
    out, err = run_rcd(shell, env, tmp_path, {"FZF_PICK": "my repo"})
    assert Path(out["PWD"]).resolve() == target.resolve(), err
    assert out["STATUS"] == "0"


@pytest.mark.parametrize("shell", SHELLS)
def test_rcd_cancel_stays_put(shell, shell_env, code_root, tmp_path):
    env, _ = shell_env
    init_repo(code_root / "a")
    out, _ = run_rcd(shell, env, tmp_path, {"FZF_EXIT": "130"})
    assert Path(out["PWD"]).resolve() == tmp_path.resolve()
    assert out["STATUS"] == "0"


@pytest.mark.parametrize("shell", SHELLS)
def test_rcd_empty_list(shell, shell_env, tmp_path):
    env, _ = shell_env
    out, err = run_rcd(shell, env, tmp_path, {"FZF_PICK": "x"})
    assert "no repositories found" in err
    assert out["STATUS"] == "1"
    assert Path(out["PWD"]).resolve() == tmp_path.resolve()


@pytest.mark.parametrize("shell", SHELLS)
def test_rcd_without_fzf(shell, shell_env, code_root, tmp_path):
    if shutil.which("fzf", path="/usr/bin:/bin"):
        pytest.skip("a system fzf is installed in /usr/bin or /bin")
    env, bin_dir = shell_env
    init_repo(code_root / "a")
    env = {**env, "PATH": f"{bin_dir}:/usr/bin:/bin"}
    out, err = run_rcd(shell, env, tmp_path)
    assert "fzf is required" in err
    assert out["STATUS"] == "1"
    assert Path(out["PWD"]).resolve() == tmp_path.resolve()


FAIL, SKIP = pytest.fail.Exception, pytest.skip.Exception


@pytest.mark.parametrize(
    ("platform", "shell", "ci", "require_zsh", "outcome"),
    [
        # Ordinary Linux CI job: bash required, zsh optional.
        ("linux", "bash", "true", None, FAIL),
        ("linux", "zsh", "true", None, SKIP),
        ("linux", "zsh", "true", "false", SKIP),
        ("linux", "zsh", "true", "0", SKIP),
        # Designated Linux CI job: zsh explicitly requested.
        ("linux", "zsh", "true", "true", FAIL),
        ("linux", "bash", "true", "true", FAIL),
        # macOS CI: both shells required.
        ("darwin", "bash", "true", None, FAIL),
        ("darwin", "zsh", "true", None, FAIL),
        ("darwin", "zsh", "true", "false", FAIL),
        # Local development: missing shells skip unless zsh is requested.
        ("linux", "bash", None, None, SKIP),
        ("linux", "zsh", None, None, SKIP),
        ("darwin", "bash", None, None, SKIP),
        ("darwin", "zsh", None, None, SKIP),
        ("darwin", "zsh", "false", None, SKIP),
        ("linux", "bash", "0", None, SKIP),
        ("linux", "zsh", "false", "true", FAIL),
        ("darwin", "zsh", None, "1", FAIL),
    ],
)
def test_missing_shell_policy(
    tmp_path, monkeypatch, platform, shell, ci, require_zsh, outcome
):
    monkeypatch.setenv("PATH", str(tmp_path))  # no shells on PATH
    monkeypatch.setattr(sys, "platform", platform)
    for name, value in (("CI", ci), (REQUIRE_ZSH, require_zsh)):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    with pytest.raises(outcome, match=shell):
        shell_path(shell)


def organizer_section() -> str:
    """The whole repository organizer guide."""
    return GUIDE


def test_documented_labels_and_exit_codes():
    section = organizer_section()
    for label in (pull.UPDATED, pull.UNCHANGED, pull.SKIPPED, pull.FAILED):
        assert label in section
    for label in (pull.ELIGIBLE, pull.INTERRUPTED):
        assert f"`{label}`" in section
    for code in ("| 0 |", "| 1 |", "| 2 |", "| 130 |"):
        assert code in section
    assert "Summary: 1 updated, 1 unchanged, 2 skipped, 1 failed" in section


def test_documented_status_example_matches():
    section = organizer_section()
    assert status.NOTE in section
    header = next(ln for ln in section.splitlines() if ln.startswith("Repository "))
    assert header.split() == list(status.HEADERS)


def test_documented_clone_examples_parse():
    section = organizer_section()
    examples = re.findall(r"repo clone (\S+@\S+:\S+|https://\S+|ssh://\S+)", section)
    assert examples
    for url in examples:
        urls.parse(url.strip("`"))


def test_rcd_documented_once():
    """The tested function is the only copy users can paste."""
    docs = [CHECKOUT / "README.md", *sorted((CHECKOUT / "docs").glob("*.md"))]
    holders = [
        p.relative_to(CHECKOUT).as_posix() for p in docs if RCD_BEGIN in p.read_text()
    ]
    assert holders == ["docs/repo.md"]
    assert GUIDE.count(RCD_BEGIN) == 1
