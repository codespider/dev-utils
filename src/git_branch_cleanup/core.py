"""Repository state collection and the branch deletion policy.

State is gathered with Git plumbing only (``for-each-ref``, ``config``,
``worktree list --porcelain -z``, ``symbolic-ref``, ``rev-parse``,
``merge-base``). :func:`classify` is a pure function of that state, so the
policy can be tested without Git.
"""

from __future__ import annotations

import enum
import fnmatch
import re
from dataclasses import dataclass
from pathlib import Path

from git_common.git import NETWORK_TIMEOUT, GitError, GitResult, run_git

BUILTIN_PROTECTED = ("main", "master", "develop", "development")
HEADS = "refs/heads/"
REMOTES = "refs/remotes/"
_OID = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")


class UsageProblem(Exception):
    """Invalid user input (reported as a usage error, exit status 2)."""


class CleanupError(Exception):
    """Operational failure (exit status 1)."""


# --------------------------------------------------------------------------
# Repository discovery
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Repo:
    toplevel: Path
    common_dir: Path


def discover(cwd: Path) -> Repo:
    """Locate the non-bare working tree containing ``cwd``."""
    probe = run_git(
        cwd,
        "rev-parse",
        "--is-bare-repository",
        "--is-inside-work-tree",
        ok_codes=(0, 128),
    )
    if probe.returncode != 0:
        raise CleanupError(f"No Git working tree found at or above {cwd}.")
    flags = probe.stdout.split()
    if len(flags) != 2:
        raise CleanupError("Could not determine repository type.")
    is_bare, inside = flags
    if is_bare == "true" or inside != "true":
        raise CleanupError(
            "A non-bare Git working tree is required "
            "(bare repositories and .git directories are not supported)."
        )
    out = run_git(
        cwd,
        "rev-parse",
        "--path-format=absolute",
        "--show-toplevel",
        "--git-common-dir",
    ).stdout.splitlines()
    if len(out) != 2:
        raise CleanupError("Could not determine the repository paths.")
    return Repo(toplevel=Path(out[0]), common_dir=Path(out[1]))


def list_remotes(repo: Repo) -> tuple[str, ...]:
    out = run_git(repo.toplevel, "remote").stdout
    return tuple(line for line in out.splitlines() if line)


def select_remote(remotes: tuple[str, ...], requested: str | None) -> str | None:
    """Pick the remote to consider. Never prefers a remote by name."""
    available = ", ".join(remotes) if remotes else "(none)"
    if requested is not None:
        if requested not in remotes:
            raise UsageProblem(
                f"Remote '{requested}' does not exist. Available remotes: {available}."
            )
        return requested
    if not remotes:
        return None
    if len(remotes) == 1:
        return remotes[0]
    raise UsageProblem(
        "This repository has several remotes; choose one with --remote. "
        f"Available remotes: {available}."
    )


# --------------------------------------------------------------------------
# Refspecs and refresh
# --------------------------------------------------------------------------


def _config_all(repo: Repo, key: str) -> list[str]:
    res = run_git(repo.toplevel, "config", "--get-all", key, ok_codes=(0, 1))
    return res.stdout.splitlines() if res.returncode == 0 else []


def _config_one(repo: Repo, key: str, *flags: str) -> str | None:
    res = run_git(repo.toplevel, "config", *flags, "--get", key, ok_codes=(0, 1))
    return res.stdout.rstrip("\n") if res.returncode == 0 else None


def fetch_refspecs(repo: Repo, remote: str) -> list[str]:
    return _config_all(repo, f"remote.{remote}.fetch")


def refresh_config_problem(
    remote: str, refspecs: list[str], mirror: bool
) -> str | None:
    """Return why refreshing ``remote`` would be unsafe, or ``None``."""
    if mirror:
        return f"Remote '{remote}' is configured as a mirror (remote.{remote}.mirror)."
    if not refspecs:
        return f"Remote '{remote}' has no fetch refspec (remote.{remote}.fetch)."
    prefix = f"{REMOTES}{remote}/"
    for spec in refspecs:
        body = spec[1:] if spec.startswith("+") else spec
        if body.startswith("^"):
            continue
        if ":" not in body:
            return f"Fetch refspec '{spec}' of remote '{remote}' has no destination."
        dst = body.split(":", 1)[1]
        if not dst.startswith(prefix):
            return (
                f"Fetch refspec '{spec}' of remote '{remote}' writes outside "
                f"{prefix}; refreshing could prune unrelated references."
            )
    return None


def _refspec_match(pattern: str, ref: str) -> str | None:
    """Return the ``*`` match of ``ref`` against ``pattern`` ('' for exact)."""
    if "*" not in pattern:
        return "" if ref == pattern else None
    pre, suf = pattern.split("*", 1)
    if ref.startswith(pre) and ref.endswith(suf) and len(ref) >= len(pre) + len(suf):
        return ref[len(pre) : len(ref) - len(suf)]
    return None


def map_to_tracking_ref(ref: str, refspecs: list[str]) -> str | None:
    """Map a remote ref (``refs/heads/x``) to its local remote-tracking ref."""
    for spec in refspecs:
        body = spec[1:] if spec.startswith("+") else spec
        if body.startswith("^") and _refspec_match(body[1:], ref) is not None:
            return None
    for spec in refspecs:
        body = spec[1:] if spec.startswith("+") else spec
        if body.startswith("^") or ":" not in body:
            continue
        src, dst = body.split(":", 1)
        star = _refspec_match(src, ref)
        if star is not None:
            return dst.replace("*", star, 1) if "*" in dst else dst
    return None


def check_refresh_allowed(repo: Repo, remote: str) -> None:
    mirror = _config_one(repo, f"remote.{remote}.mirror", "--type=bool") == "true"
    problem = refresh_config_problem(remote, fetch_refspecs(repo, remote), mirror)
    if problem:
        raise CleanupError(f"Refusing to refresh: {problem}")


def fetch_remote(repo: Repo, remote: str) -> None:
    """Fetch and prune only ``remote``'s remote-tracking refs. Never touches tags."""
    run_git(
        repo.toplevel,
        "-c",
        f"remote.{remote}.followRemoteHEAD=never",
        "fetch",
        "--prune",
        "--no-prune-tags",
        "--no-tags",
        "--no-recurse-submodules",
        "--no-write-fetch-head",
        "--no-auto-maintenance",
        "--end-of-options",
        remote,
        timeout=NETWORK_TIMEOUT,
    )


@dataclass(frozen=True)
class RemoteHead:
    """The remote's HEAD as advertised by the remote itself."""

    branch_ref: str | None  # e.g. refs/heads/main, or None if not advertised


def query_remote_head(repo: Repo, remote: str) -> RemoteHead:
    out = run_git(
        repo.toplevel,
        "ls-remote",
        "--symref",
        "--end-of-options",
        remote,
        "HEAD",
        timeout=NETWORK_TIMEOUT,
    ).stdout
    for line in out.splitlines():
        if line.startswith("ref: ") and line.endswith("\tHEAD"):
            target = line[len("ref: ") : -len("\tHEAD")]
            if target.startswith(HEADS):
                return RemoteHead(target)
    return RemoteHead(None)


# --------------------------------------------------------------------------
# State collection
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Ref:
    name: str
    oid: str
    symref: str


@dataclass(frozen=True)
class BranchInfo:
    name: str  # short name, e.g. feature/x
    oid: str
    cfg_remote: tuple[str, ...]  # branch.<name>.remote values
    cfg_merge: tuple[str, ...]  # branch.<name>.merge values
    upstream_ref: str  # %(upstream): mapped remote-tracking ref, '' if none
    merged_base: bool | None  # None when the base is unknown
    merged_head: bool | None  # None when HEAD has no commit

    @property
    def ref(self) -> str:
        return HEADS + self.name


@dataclass(frozen=True)
class Base:
    ref: str
    oid: str
    display: str
    note: str  # e.g. "verified against remote"


@dataclass(frozen=True)
class RepoState:
    repo: Repo
    head_ref: str | None  # refs/heads/x, or None when detached
    head_oid: str | None  # None when the current branch has no commits
    branches: tuple[BranchInfo, ...]
    remotes: tuple[str, ...]
    remote: str | None
    remote_refs: frozenset[str]
    base: Base | None
    base_problem: str | None
    default_names: frozenset[str]
    worktree_branches: dict[str, str]  # refs/heads/x -> worktree path
    in_progress: dict[str, str]  # short branch name -> description
    protect_patterns: tuple[str, ...]
    blockers: tuple[str, ...]  # reasons deletion is disabled for this run
    refreshed: bool

    def branch(self, name: str) -> BranchInfo | None:
        for b in self.branches:
            if b.name == name:
                return b
        return None


def _all_refs(repo: Repo) -> dict[str, Ref]:
    out = run_git(
        repo.toplevel,
        "for-each-ref",
        "--format=%(refname)%00%(objectname)%00%(symref)",
    ).stdout
    refs: dict[str, Ref] = {}
    for line in out.splitlines():
        parts = line.split("\0")
        if len(parts) != 3:
            raise CleanupError("Unexpected output from git for-each-ref.")
        refs[parts[0]] = Ref(*parts)
    return refs


def _upstream_refs(repo: Repo) -> dict[str, str]:
    out = run_git(
        repo.toplevel, "for-each-ref", "--format=%(refname)%00%(upstream)", HEADS
    ).stdout
    result = {}
    for line in out.splitlines():
        name, _, upstream = line.partition("\0")
        result[name] = upstream
    return result


def _branch_config(repo: Repo) -> dict[str, dict[str, list[str]]]:
    res = run_git(
        repo.toplevel,
        "config",
        "-z",
        "--get-regexp",
        r"^branch\..*\.(remote|merge)$",
        ok_codes=(0, 1),
    )
    config: dict[str, dict[str, list[str]]] = {}
    if res.returncode != 0:
        return config
    for record in res.stdout.split("\0"):
        if not record:
            continue
        key, _, value = record.partition("\n")
        for var in ("remote", "merge"):
            suffix = "." + var
            if key.startswith("branch.") and key.endswith(suffix):
                name = key[len("branch.") : -len(suffix)]
                config.setdefault(name, {"remote": [], "merge": []})[var].append(value)
    return config


def _merged_set(repo: Repo, oid: str) -> set[str]:
    out = run_git(
        repo.toplevel, "for-each-ref", f"--merged={oid}", "--format=%(refname)", HEADS
    ).stdout
    return set(out.splitlines())


def _worktrees(repo: Repo) -> dict[str, str]:
    out = run_git(repo.toplevel, "worktree", "list", "--porcelain", "-z").stdout
    branches: dict[str, str] = {}
    path = ""
    for fld in out.split("\0"):
        if fld.startswith("worktree "):
            path = fld[len("worktree ") :]
        elif fld.startswith("branch "):
            branches[fld[len("branch ") :]] = path
    return branches


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="surrogateescape").strip()
    except OSError:
        return None


def _in_progress(repo: Repo, refs: dict[str, Ref]) -> tuple[dict[str, str], list[str]]:
    """Find branches being rebased or bisected in any worktree.

    Returns (protected branch -> description, unattributable operations).
    """
    admin_dirs: list[tuple[Path, str]] = [
        (repo.common_dir, str(repo.common_dir.parent))
    ]
    linked = repo.common_dir / "worktrees"
    if linked.is_dir():
        for adm in sorted(linked.iterdir()):
            gitdir = _read_text(adm / "gitdir")
            where = str(Path(gitdir).parent) if gitdir else adm.name
            admin_dirs.append((adm, where))

    found: dict[str, str] = {}
    unknown: list[str] = []
    for adm, where in admin_dirs:
        for sub in ("rebase-merge", "rebase-apply"):
            state_dir = adm / sub
            if not state_dir.is_dir():
                continue
            if (state_dir / "applying").exists():
                continue  # `git am` keeps HEAD on the branch
            head_name = _read_text(state_dir / "head-name")
            if head_name is None or not head_name:
                unknown.append(f"rebase in {where}")
            elif head_name.startswith(HEADS):
                found[head_name[len(HEADS) :]] = f"Rebase in progress in {where}"
            elif head_name != "detached HEAD":
                unknown.append(f"rebase in {where}")
        bisect = adm / "BISECT_START"
        if bisect.exists():
            start = _read_text(bisect)
            if not start:
                unknown.append(f"bisect in {where}")
            elif HEADS + start in refs:
                found[start] = f"Bisect in progress in {where}"
            elif not _OID.match(start):
                unknown.append(f"bisect in {where}")
    return found, unknown


def _remote_of(ref: str, remotes: tuple[str, ...]) -> tuple[str, str] | None:
    """Split refs/remotes/<remote>/<branch> using the longest matching remote."""
    for remote in sorted(remotes, key=len, reverse=True):
        prefix = f"{REMOTES}{remote}/"
        if ref.startswith(prefix):
            return remote, ref[len(prefix) :]
    return None


def resolve_explicit_base(repo: Repo, base: str, refs: dict[str, Ref]) -> str:
    """Resolve ``--base`` to exactly one branch or remote-tracking ref."""
    if base.startswith("refs/"):
        if base not in refs:
            raise UsageProblem(f"--base '{base}' does not exist.")
        if not base.startswith((HEADS, REMOTES)):
            raise UsageProblem(
                f"--base must be a local branch or remote-tracking ref, not '{base}'."
            )
        full = base
    else:
        matches = [r for r in (HEADS + base, REMOTES + base) if r in refs]
        if "refs/tags/" + base in refs:
            raise UsageProblem(
                f"--base '{base}' is ambiguous: a tag with that name exists."
            )
        if not matches:
            raise UsageProblem(
                f"--base '{base}' is not a local branch or remote-tracking ref "
                "(commit IDs and tags are not accepted)."
            )
        if len(matches) > 1:
            raise UsageProblem(
                f"--base '{base}' is ambiguous: matches {' and '.join(matches)}."
            )
        full = matches[0]
    symref = refs[full].symref
    if symref:
        if symref not in refs:
            raise UsageProblem(f"--base '{base}' points to missing ref '{symref}'.")
        full = symref
    res = run_git(
        repo.toplevel,
        "rev-parse",
        "--verify",
        "--quiet",
        "--end-of-options",
        full + "^{commit}",
        ok_codes=(0, 1),
    )
    if res.returncode != 0:
        raise UsageProblem(f"--base '{base}' does not point to a commit.")
    return full


def validate_base(repo: Repo, base: str) -> None:
    """Check ``--base`` before anything else runs (usage errors exit 2)."""
    resolve_explicit_base(repo, base, _all_refs(repo))


def _display_ref(ref: str) -> str:
    for prefix in (HEADS, REMOTES):
        if ref.startswith(prefix):
            return ref[len(prefix) :]
    return ref


def collect_state(
    repo: Repo,
    *,
    remotes: tuple[str, ...],
    remote: str | None,
    base_arg: str | None,
    protect: tuple[str, ...],
    refreshed: bool,
    remote_head: RemoteHead | None,
) -> RepoState:
    """Gather everything the policy needs, using read-only Git commands."""
    top = repo.toplevel
    refs = _all_refs(repo)

    head = run_git(top, "symbolic-ref", "--quiet", "HEAD", ok_codes=(0, 1))
    head_ref = head.stdout.strip() if head.returncode == 0 else None
    head_res = run_git(
        top, "rev-parse", "--verify", "--quiet", "HEAD^{commit}", ok_codes=(0, 1)
    )
    head_oid = head_res.stdout.strip() if head_res.returncode == 0 else None

    blockers: list[str] = []
    default_names: set[str] = set()
    init_default = _config_one(repo, "init.defaultBranch")
    if init_default:
        default_names.add(init_default)

    remote_refs: frozenset[str] = frozenset()
    refspecs: list[str] = []
    local_head_target = ""
    if remote is None:
        blockers.append("No remote is configured, so no upstream can be verified.")
    else:
        prefix = f"{REMOTES}{remote}/"
        remote_refs = frozenset(
            r for r, info in refs.items() if r.startswith(prefix) and not info.symref
        )
        refspecs = fetch_refspecs(repo, remote)
        head_symref = refs.get(prefix + "HEAD")
        local_head_target = head_symref.symref if head_symref else ""
        if local_head_target.startswith(prefix):
            default_names.add(local_head_target[len(prefix) :])

    # ---- base selection
    base: Base | None = None
    base_problem: str | None = None
    if base_arg is not None:
        full = resolve_explicit_base(repo, base_arg, refs)
        note = "local branch" if full.startswith(HEADS) else "remote-tracking ref"
        if full.startswith(HEADS):
            note += "; not updated by refresh"
        base = Base(full, refs[full].oid, _display_ref(full), note)
        if remote_head is not None and remote_head.branch_ref:
            default_names.add(remote_head.branch_ref[len(HEADS) :])
    elif remote is None:
        base_problem = "no remote is configured; use --base REF"
    elif remote_head is None:
        # Offline: use the locally recorded remote HEAD, unverified.
        if not local_head_target:
            base_problem = (
                f"{REMOTES}{remote}/HEAD is not set; use --base REF, or --refresh "
                "to verify the remote's default branch"
            )
        elif local_head_target not in refs:
            base_problem = (
                f"{REMOTES}{remote}/HEAD points to missing {local_head_target}"
            )
        else:
            base = Base(
                local_head_target,
                refs[local_head_target].oid,
                _display_ref(local_head_target),
                "not verified against remote",
            )
    else:
        verified = remote_head.branch_ref
        if verified is None:
            base_problem = (
                f"remote '{remote}' does not advertise a default branch; use --base REF"
            )
        else:
            default_names.add(verified[len(HEADS) :])
            tracking = map_to_tracking_ref(verified, refspecs)
            if tracking is None or tracking not in refs:
                base_problem = (
                    f"the remote's default branch {verified} has no remote-tracking "
                    "ref after refresh; use --base REF"
                )
            elif local_head_target and local_head_target != tracking:
                base_problem = (
                    f"local {REMOTES}{remote}/HEAD points to "
                    f"{_display_ref(local_head_target)} but the remote's default "
                    f"branch is {_display_ref(tracking)}. Run 'git remote set-head "
                    f"{remote} --auto' to update it, or pass --base REF"
                )
            else:
                note = "verified against remote"
                if not local_head_target:
                    note += f"; local {remote}/HEAD is not set"
                base = Base(tracking, refs[tracking].oid, _display_ref(tracking), note)
    if base_problem:
        blockers.append(f"Base undetermined: {base_problem}.")

    # ---- branches
    upstreams = _upstream_refs(repo)
    config = _branch_config(repo)
    merged_base = _merged_set(repo, base.oid) if base else set()
    merged_head = _merged_set(repo, head_oid) if head_oid else set()
    branches = []
    for ref, info in sorted(refs.items()):
        if not ref.startswith(HEADS) or info.symref:
            continue
        name = ref[len(HEADS) :]
        cfg = config.get(name, {"remote": [], "merge": []})
        branches.append(
            BranchInfo(
                name=name,
                oid=info.oid,
                cfg_remote=tuple(cfg["remote"]),
                cfg_merge=tuple(cfg["merge"]),
                upstream_ref=upstreams.get(ref, ""),
                merged_base=(ref in merged_base) if base else None,
                merged_head=(ref in merged_head) if head_oid else None,
            )
        )

    in_progress, unknown_ops = _in_progress(repo, refs)
    for op in unknown_ops:
        blockers.append(f"An in-progress {op} could not be attributed to a branch.")

    patterns = tuple(_config_all(repo, "branch-cleanup.protect")) + tuple(protect)

    return RepoState(
        repo=repo,
        head_ref=head_ref,
        head_oid=head_oid,
        branches=tuple(branches),
        remotes=remotes,
        remote=remote,
        remote_refs=remote_refs,
        base=base,
        base_problem=base_problem,
        default_names=frozenset(default_names),
        worktree_branches=_worktrees(repo),
        in_progress=in_progress,
        protect_patterns=patterns,
        blockers=tuple(blockers),
        refreshed=refreshed,
    )


# --------------------------------------------------------------------------
# Policy
# --------------------------------------------------------------------------


class Reason(enum.Enum):
    CURRENT = "Current branch"
    WORKTREE = "Checked out in another worktree"
    IN_PROGRESS = "Operation in progress"
    DEFAULT = "Default branch"
    BASE = "Base branch"
    PROTECTED = "Protected branch"
    NO_UPSTREAM = "No upstream"
    LOCAL_UPSTREAM = "Tracks a local branch"
    OTHER_REMOTE = "Tracks another remote"
    AMBIGUOUS = "Upstream state cannot be verified"
    ACTIVE = "Active upstream"
    MERGE_UNKNOWN = "Merge status unknown (no base)"
    UNMERGED = "Contains unmerged commits"
    NOT_IN_HEAD = "Not merged into current HEAD"
    ELIGIBLE = "Upstream gone, merged"


@dataclass(frozen=True)
class Decision:
    branch: BranchInfo
    reason: Reason
    detail: str = ""
    candidate: bool = False  # eligible after a verified refresh
    potential: bool = False  # would be eligible, but upstream absence is unverified

    @property
    def text(self) -> str:
        return (
            f"{self.reason.value} ({self.detail})" if self.detail else self.reason.value
        )


def _base_branch_name(state: RepoState) -> str | None:
    if state.base is None:
        return None
    ref = state.base.ref
    if ref.startswith(HEADS):
        return ref[len(HEADS) :]
    split = _remote_of(ref, state.remotes)
    return split[1] if split else None


def _protected_by(name: str, patterns: tuple[str, ...]) -> str | None:
    for pattern in patterns:
        if fnmatch.fnmatchcase(name, pattern):
            return pattern
    return None


def classify_branch(state: RepoState, b: BranchInfo) -> Decision:
    """Decide one branch. First matching rule wins; anything unknown is kept."""
    if state.head_ref == b.ref:
        return Decision(b, Reason.CURRENT)
    if b.ref in state.worktree_branches:
        return Decision(b, Reason.WORKTREE, state.worktree_branches[b.ref])
    if b.name in state.in_progress:
        return Decision(b, Reason.IN_PROGRESS, state.in_progress[b.name])
    if b.name in state.default_names:
        return Decision(b, Reason.DEFAULT)
    if b.name == _base_branch_name(state):
        return Decision(b, Reason.BASE)
    if b.name in BUILTIN_PROTECTED:
        return Decision(b, Reason.PROTECTED)
    pattern = _protected_by(b.name, state.protect_patterns)
    if pattern is not None:
        return Decision(b, Reason.PROTECTED, f"matches '{pattern}'")

    # ---- upstream state
    if not b.cfg_remote and not b.cfg_merge:
        return Decision(b, Reason.NO_UPSTREAM)
    if len(b.cfg_remote) != 1 or len(b.cfg_merge) != 1:
        return Decision(
            b, Reason.AMBIGUOUS, "incomplete or repeated upstream configuration"
        )
    cfg_remote = b.cfg_remote[0]
    if cfg_remote == ".":
        return Decision(b, Reason.LOCAL_UPSTREAM)
    if cfg_remote not in state.remotes:
        return Decision(
            b, Reason.AMBIGUOUS, "upstream remote is not a configured remote"
        )
    if cfg_remote != state.remote:
        return Decision(b, Reason.OTHER_REMOTE, f"'{cfg_remote}'")
    prefix = f"{REMOTES}{state.remote}/"
    if not b.upstream_ref or not b.upstream_ref.startswith(prefix):
        return Decision(
            b, Reason.AMBIGUOUS, "not covered by the remote's fetch refspec"
        )
    if b.upstream_ref in state.remote_refs:
        return Decision(b, Reason.ACTIVE)

    # ---- upstream absent: merge status
    if b.merged_base is None:
        return Decision(b, Reason.MERGE_UNKNOWN)
    if not b.merged_base:
        return Decision(b, Reason.UNMERGED)
    if not b.merged_head:
        return Decision(
            b,
            Reason.NOT_IN_HEAD,
            "git branch -d would refuse; update the current branch to allow deletion",
        )
    if state.refreshed:
        return Decision(b, Reason.ELIGIBLE, candidate=True)
    return Decision(b, Reason.ELIGIBLE, potential=True)


def classify(state: RepoState) -> list[Decision]:
    return [classify_branch(state, b) for b in state.branches]


# --------------------------------------------------------------------------
# Revalidation and deletion
# --------------------------------------------------------------------------


def _is_ancestor(repo: Repo, oid: str, target: str) -> bool:
    res = run_git(
        repo.toplevel, "merge-base", "--is-ancestor", oid, target, ok_codes=(0, 1)
    )
    return res.returncode == 0


def revalidate(confirmed: RepoState, current: RepoState, name: str) -> str | None:
    """Return why ``name`` must be skipped now, or ``None`` if still eligible."""
    old = confirmed.branch(name)
    new = current.branch(name)
    if old is None or new is None:
        return "Branch no longer exists"
    if (current.head_ref, current.head_oid) != (confirmed.head_ref, confirmed.head_oid):
        return "HEAD changed since confirmation"
    old_base = (confirmed.base.ref, confirmed.base.oid) if confirmed.base else None
    new_base = (current.base.ref, current.base.oid) if current.base else None
    if old_base != new_base:
        return "Base changed since confirmation"
    if new.oid != old.oid:
        return "Branch tip changed since confirmation"
    if (new.cfg_remote, new.cfg_merge, new.upstream_ref) != (
        old.cfg_remote,
        old.cfg_merge,
        old.upstream_ref,
    ):
        return "Upstream configuration changed since confirmation"
    if current.blockers:
        return "Deletion disabled: " + " ".join(current.blockers)
    decision = classify_branch(current, new)
    if not decision.candidate:
        return f"No longer eligible: {decision.text}"
    assert current.base is not None and current.head_oid is not None
    try:
        if not _is_ancestor(current.repo, new.oid, current.base.oid):
            return "No longer merged into base"
        if not _is_ancestor(current.repo, new.oid, current.head_oid):
            return "No longer merged into HEAD"
    except GitError as exc:
        return f"Merge status could not be verified: {exc}"
    return None


def delete_branch(repo: Repo, name: str) -> GitResult:
    """Safe delete only. Git refuses unmerged or checked-out branches."""
    return run_git(
        repo.toplevel,
        "branch",
        "-d",
        "--end-of-options",
        name,
        ok_codes=tuple(range(256)),
    )
