"""``repo clone``: validated, root-confined, non-overwriting clones.

Sequence (see design D7): validate the destination, create missing parents
(recorded), atomically reserve the destination with ``mkdir``, clone into a
hidden staging directory next to it, then rename the clone onto the empty
reservation. A failure removes only what this run created.
"""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
from collections.abc import Callable
from pathlib import Path

from git_common.git import run_git

from .config import Root
from .discovery import is_working_tree
from .errors import OperationFailed, UsageProblem
from .urls import CloneSource

CLONE_TIMEOUT = 1800.0
STAGING_PREFIX = ".repo-clone-"


class CloneError(OperationFailed):
    pass


def destination_parts(source: CloneSource, layout: str) -> tuple[str, ...]:
    if layout in ("auto", "flat"):
        return (source.name,)
    if not source.namespace:
        raise UsageProblem(
            f"Cannot clone {source.display!r} with --layout hierarchical: the URL "
            "has no namespace (<host>/<namespace>/<name>). Use --layout flat."
        )
    return (source.host, *source.namespace, source.name)


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def check_destination(root: Root, parts: tuple[str, ...], layout: str) -> Path:
    """Validate a destination without writing anything; return its path."""
    real_root = os.path.realpath(root.path)
    current = root.path
    for part in parts[:-1]:
        current = current / part
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            break
        if stat.S_ISLNK(st.st_mode):
            target = os.path.realpath(current)
            if not _inside(target, real_root):
                raise CloneError(
                    f"{current} is a symbolic link to {target}, outside the "
                    f"repository root {root.path}; refusing to clone through it."
                )
            if not os.path.isdir(target):
                raise CloneError(f"{current} is not a directory.")
        elif not stat.S_ISDIR(st.st_mode):
            raise CloneError(f"{current} exists and is not a directory.")
        if is_working_tree(current):
            raise CloneError(
                f"{current} is a Git working tree; refusing to clone inside it."
            )
    destination = root.path.joinpath(*parts)
    if os.path.lexists(destination):
        hint = (
            " Use --layout hierarchical to clone into <root>/<host>/<namespace>/"
            "<name> instead."
            if len(parts) == 1
            else ""
        )
        raise CloneError(f"Destination {destination} already exists.{hint}")
    if not _inside(os.path.realpath(destination), real_root):
        raise CloneError(f"Destination {destination} resolves outside {root.path}.")
    return destination


def _create_parents(root: Path, parts: tuple[str, ...]) -> list[Path]:
    created: list[Path] = []
    current = root
    for part in parts:
        current = current / part
        try:
            os.mkdir(current)
            created.append(current)
        except FileExistsError:
            if not os.path.isdir(current):
                raise CloneError(f"{current} exists and is not a directory.") from None
    return created


def _reserve(destination: Path) -> None:
    try:
        os.mkdir(destination)
    except FileExistsError:
        raise CloneError(
            f"Destination {destination} appeared while preparing the clone; "
            "it was left untouched."
        ) from None


def _git_clone(parent: Path, url: str, target: Path) -> None:
    run_git(
        parent,
        "-c",
        "submodule.recurse=false",
        "clone",
        "--quiet",
        "--end-of-options",
        url,
        str(target),
        timeout=CLONE_TIMEOUT,
    )


def clone(
    root: Root,
    source: CloneSource,
    layout: str,
    notify: Callable[[str], None] = lambda _msg: None,
) -> Path:
    parts = destination_parts(source, layout)
    destination = check_destination(root, parts, layout)
    created: list[Path] = []
    reserved = False
    staging: Path | None = None
    succeeded = False
    try:
        created = _create_parents(root.path, parts[:-1])
        _reserve(destination)
        reserved = True
        notify(f"cloning {source.display} into {destination}")
        staging = Path(tempfile.mkdtemp(prefix=STAGING_PREFIX, dir=destination.parent))
        target = staging / parts[-1]
        _git_clone(destination.parent, source.url, target)
        try:
            os.rename(target, destination)
        except OSError as exc:
            raise CloneError(
                f"{destination} changed while cloning ({exc.strerror}); the clone "
                "was discarded and the destination left untouched."
            ) from None
        reserved = False
        staging.rmdir()
        staging = None
        succeeded = True
        return destination
    finally:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
        if reserved:
            try:
                os.rmdir(destination)
            except OSError:
                pass
        if not succeeded:
            # rmdir only removes directories that are still empty.
            for path in reversed(created):
                try:
                    os.rmdir(path)
                except OSError:
                    break
