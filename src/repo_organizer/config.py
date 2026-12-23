"""Repository root and layout resolution.

The root is resolved on every invocation: ``--root`` wins over ``REPO_HOME``,
which wins over ``~/code``. Paths are made absolute and lexically normalised but
symbolic links are *not* resolved, so output looks like the user's own root.
Nothing here creates directories.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .discovery import is_working_tree
from .errors import UsageProblem

DEFAULT_ROOT = "~/code"
ENV_VAR = "REPO_HOME"
LAYOUTS = ("auto", "flat", "hierarchical")


@dataclass(frozen=True)
class Root:
    path: Path
    source: str

    @property
    def real(self) -> Path:
        return Path(os.path.realpath(self.path))


def resolve_root(option: str | None, environ: dict[str, str] | None = None) -> Root:
    env = os.environ if environ is None else environ
    if option is not None:
        if not option:
            raise UsageProblem("--root must not be empty.")
        raw, source = option, "--root"
    elif env.get(ENV_VAR):
        raw, source = env[ENV_VAR], ENV_VAR
    else:
        raw, source = DEFAULT_ROOT, f"default {DEFAULT_ROOT}"
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    return Root(Path(os.path.normpath(path)), source)


def validate_root(root: Root) -> Root:
    """Check that the root is an existing, readable directory that is not a repo."""
    where = f"{root.path} (from {root.source})"
    hint = f"Create it, or choose another root with --root or {ENV_VAR}."
    try:
        is_dir = root.path.is_dir()
        exists = is_dir or root.path.exists()
    except OSError as exc:
        msg = f"Cannot access repository root {where}: {exc.strerror}."
        raise UsageProblem(msg) from exc
    if not exists:
        raise UsageProblem(f"Repository root {where} does not exist. {hint}")
    if not is_dir:
        raise UsageProblem(f"Repository root {where} is not a directory. {hint}")
    if not os.access(root.path, os.R_OK | os.X_OK):
        raise UsageProblem(
            f"Repository root {where} is not readable. Check its permissions."
        )
    if is_working_tree(root.path):
        raise UsageProblem(
            f"Repository root {where} is itself a Git working tree. The root must "
            "be the directory that contains your repositories."
        )
    return root
