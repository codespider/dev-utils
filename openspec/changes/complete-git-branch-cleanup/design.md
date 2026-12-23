# Design

## Context

See `proposal.md` (Why) for motivation and `specs/git-branch-cleanup/spec.md` for the behaviour contract. This section records only the facts that shape the approach, all observed read-only on 2026-12-24.

**Packaging today.** `pyproject.toml` uses setuptools with `package-dir = {"" = "src"}` and `py-modules = ["jwt_util"]`; the only script is `jwt-decode = "jwt_util:cli"`. Neither `src/git_clean.py` nor `src/cli/` is included in the wheel. There is no `tests/` directory, no pytest or Ruff configuration, and no dev dependency group. `.envrc` uses `layout uv`.

**Three existing cleanup implementations** (none was executed during this analysis):

| | `src/cli/tasks.py::git_clean` (committed) | `src/git_clean.py` staged | `src/git_clean.py` unstaged |
|---|---|---|---|
| CLI | Invoke task, `__main__` runs `git-clean git-clean` | Click `@click.command` | `typer.run(cli)` |
| Git execution | `c.run(f"git branch -D {branch}")` — shell string, **branch name interpolated** (`;` is legal in ref names → command injection) | `subprocess.run(list)` | `plumbum.local["git"][args].run(retcode=None)` |
| Refresh | `git fetch --prune` with no remote argument: fetches the default remote only (current branch's upstream remote, else `origin`; all remotes only if `fetch.all=true`), tag handling per config | same | same |
| Discovery | `git branch -vv \| grep gone` / `grep -v origin` | `git branch -vv` + Python substring tests | same |
| "Gone" test | `grep gone` anywhere in line (matches commit subjects) | `"[gone]"`, `"gone]"`, or `" gone"` anywhere (matches subjects) | same |
| "No upstream" test | line lacks `origin` | same | same |
| Deletion | `git branch -D` (force) | `git branch -D` | `git branch -D` |
| Preview / confirm | none | none | none |
| Failure handling | bare `except`, continues | prints stderr, exits 0 | prints stderr, exits 0 |

Shared defects in all three: any branch whose `-vv` line lacks the text `origin` is force-deleted — local-only work, branches on other remotes, and `main` itself in a repository whose remote is named `upstream`. Name parsing returns `+` for branches checked out in another worktree and `(HEAD` for a detached HEAD. The unstaged version changes only the libraries (adding `typer`, `plumbum` and seven transitive packages including `rich` and Windows-only `pywin32`), not the policy. Conclusion: **the intent (remove local branches whose remote branch was deleted after merge) is preserved; none of the code is.**

**Dependency changes in the working tree.** The unstaged `pyproject.toml`/`uv.lock` diff consists solely of `typer>=0.12.0` and `plumbum>=1.8.2` plus their transitive packages. There are no unrelated dependency changes to preserve. `invoke` remains a runtime dependency used only by the unpackaged `src/cli/tasks.py`; moving it is out of scope.

**Quality-gate baseline (pre-existing, before any change).** With Ruff 0.17.8 (Homebrew; no project config, so version-dependent defaults apply):

- `ruff check src`: 25 findings — 18 in `src/jwt_util.py` (UP045 ×8, UP006 ×6, UP035, I001, UP017, BLE001), 4 in `src/cli/tasks.py` (E722 ×2, F541, I001), 3 in `src/git_clean.py` (to be removed).
- `ruff format --check src`: `src/jwt_util.py` and `src/cli/tasks.py` would be reformatted.
- `uv lock --check`: passes against the current (unstaged) `pyproject.toml`.
- `pytest`: not installed; no tests exist.

**Environment.** Git 2.98 locally; the design targets Git ≥ 2.36 so it works with current macOS Command Line Tools and mainstream Linux distributions.

## Goals / Non-Goals

**Goals:**
- A small, dependency-free (beyond Click) implementation whose deletion policy is a pure function of collected repository state, so the policy can be unit-tested exhaustively and integration-tested against real repositories.
- Every destructive step is guarded twice: once by our policy and once by Git's own safe delete.
- Output that explains each decision and tells the user whether remote information is fresh.

**Non-Goals:**
- Detecting squash or rebase merges (patch-id / tree comparison). Such branches are always kept.
- Any network call other than the single scoped `git fetch`.
- Configuration files, plugins, colour themes, or a shared dev-utils CLI framework.
- Windows support (not tested; nothing deliberately excludes it).

## Decisions

### D1. Click, not Typer

Click is already a runtime dependency (`jwt_util.py`) and is what Typer is built on. Typer would add `rich`, `shellingham`, `typing-extensions`, `markdown-it-py`, `mdurl` and `pygments` for type-hint-driven option declaration — a convenience that does not pay for itself in a single command with six options. Click provides everything required: `click.confirm(default=False)`, `click.Choice`, `multiple=True` options, `click.UsageError` (exit 2), and `click.testing.CliRunner`. Mutually exclusive options need a few lines of manual validation in either library.
*Alternative considered:* keeping the unstaged Typer rewrite — rejected; it changes no behaviour and adds seven packages.

### D2. `subprocess` with one thin helper, not Plumbum

A ~40-line helper `run_git(repo: Path, *args, timeout: float = 30, check: bool = True) -> GitResult` in `git_branch_cleanup/git.py`:

- Always `subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="surrogateescape", timeout=..., shell=False, stdin=subprocess.DEVNULL)`. `os.chdir` is never called.
- Environment: inherited, plus `GIT_OPTIONAL_LOCKS=0` (prevents opportunistic index refreshes during read-only commands), `GIT_TERMINAL_PROMPT=0` (an HTTPS credential prompt fails instead of hanging), and `LC_ALL`/`LANG` left untouched so Git's error messages stay in the user's language. **No decision is ever based on parsing Git's human-readable messages** — only on exit codes and structured output.
- `FileNotFoundError` → `GitNotFound`; `subprocess.TimeoutExpired` → `GitTimeout`; non-zero exit with `check=True` → `GitError(args, returncode, stderr)`. All carry the subcommand for diagnostics. The CLI converts them into a one-line message and exit status 1 (no tracebacks).
- `redact(text)` masks `scheme://user[:pass]@` → `scheme://***@` and is applied to every stderr string before display. Remote URLs are never printed.
- Option-injection defence: positional values that originate from refs are passed as full ref names (`refs/heads/<name>`) or object IDs wherever Git accepts them, and `--end-of-options` precedes any remaining user-derived positional (supported by all parse-options commands since Git 2.24). Git's ref-format rules already forbid a leading `-` in branch names; this is defence in depth.
- Timeouts: 30 s for local commands, 120 s for `git fetch`. Constants, not options.

*Alternative considered:* Plumbum — rejected: extra dependency (and `pywin32` on Windows), its `local` command builder offers nothing over an argument list, and its exception and retcode conventions would have to be wrapped anyway.

### D3. Structured Git plumbing, never `git branch -vv`

`git branch -vv` is porcelain: its layout, markers (`*`, `+`), truncation and the `[gone]` text are for humans, the subject line is free text, and translated builds change it. All data comes from:

| Need | Command (run with `cwd = <toplevel>`) |
|---|---|
| Working tree check | `git rev-parse --is-bare-repository --is-inside-work-tree`, then `git rev-parse --show-toplevel --git-common-dir` |
| Current branch | `git symbolic-ref --quiet HEAD` (exit 1 ⇒ detached; unborn branch still resolves) |
| Local branches | `git for-each-ref --format=%(refname)%00%(objectname)%00%(upstream) refs/heads/` — fields NUL-separated; ref names cannot contain NUL or newline, so splitting records on `\n` is safe |
| Upstream configuration | `git config -z --get-regexp ^branch\..*\.(remote\|merge)$` (distinguishes "never configured" from "configured but unmappable") |
| Remotes, fetch refspecs | `git remote`; `git config --get-all remote.<r>.fetch` |
| Remote-tracking refs present | `git for-each-ref --format=%(refname) refs/remotes/<r>/` |
| Default branch | `git symbolic-ref --quiet refs/remotes/<r>/HEAD`; `git config --get init.defaultBranch` |
| Base resolution | exact lookups among collected refs + `git rev-parse --verify --end-of-options <fullref>^{commit}` |
| Merged sets (bulk) | `git for-each-ref --merged=<base-oid> --format=%(refname) refs/heads/` and the same with `HEAD`'s oid |
| Per-branch ancestry (revalidation) | `git merge-base --is-ancestor <tip-oid> <base-oid>` (0 = yes, 1 = no, other = error ⇒ ambiguous) |
| Worktree checkouts | `git worktree list --porcelain -z` (`branch refs/heads/…` records; prunable/locked worktrees still count) |
| Rebase/bisect state | read-only file checks under `<common-dir>` and `<common-dir>/worktrees/*/`: `rebase-merge/head-name`, `rebase-apply/head-name`, `BISECT_START` |
| User protection | `git config --get-all branch-cleanup.protect` (exit 1 ⇒ none) |

Upstream state is computed, not read from `%(upstream:track)`: `branch.<b>.remote` + `branch.<b>.merge` determine whether an upstream is configured and on which remote; `%(upstream)` gives the remote-tracking ref Git maps it to (empty when the merge ref is not covered by the remote's fetch refspec ⇒ **ambiguous**); presence in the `refs/remotes/<r>/` set decides active vs absent. `branch.<b>.remote = .` ⇒ tracks a local branch. A `branch.<b>.remote` holding a URL rather than a remote name ⇒ ambiguous.

### D4. Module layout (no framework, three modules)

```
src/git_branch_cleanup/
  __init__.py     # version only
  __main__.py     # python -m git_branch_cleanup → cli.main()
  git.py          # run_git, GitResult, errors, redact, version check
  core.py         # RepoState collection, classify() (pure), revalidate(), Decision/Reason types
  cli.py          # Click command, option validation, report rendering, apply flow
```

`classify(state: RepoState, *, refreshed: bool, protect: list[str]) -> list[Decision]` is a pure function over frozen dataclasses — no I/O — so the full eligibility matrix is unit-tested with hand-built states, while integration tests cover collection against real repositories. Reasons are an `Enum` with fixed display text so tests assert on reasons, not prose. A package is chosen over a single `py-module` because the CLI, policy and process layers have different test styles; this is the only structure introduced.

### D5. CLI surface and simplification

```
git-branch-cleanup [--dry-run | --refresh | --apply] [--remote NAME] [--base REF] [--protect PATTERN ...]
```

| Invocation | Network | Local mutation | Deletes |
|---|---|---|---|
| *(none)* / `--dry-run` | no | none | no |
| `--refresh` (also with `--dry-run`) | scoped fetch | `refs/remotes/<r>/*` only | no |
| `--apply` | scoped fetch | `refs/remotes/<r>/*`, then confirmed `refs/heads/*` (+ their `branch.<b>.*` config, removed by Git) | yes, after confirmation |

Simplifications applied to the requested surface:
- `--apply` **implies** `--refresh` (there is no unrefreshed apply), so users never need both.
- `--dry-run` is kept as an explicit, self-documenting alias for the default (useful in scripts and muscle memory) and is rejected only with `--apply`.
- No `--yes`, no `--force`, no `--verbose` in this release. A `-C <path>` option was considered and rejected: it duplicates `cd`, and the one-repository rule is easier to see with the cwd.
- `--protect PATTERN` (repeatable) and multi-valued Git config `branch-cleanup.protect` (any scope, read with `git config --get-all`) are **unioned** with the built-in protections. There is no precedence in the sense of overriding: protection is additive and nothing can un-protect a branch. Pattern syntax is Python `fnmatch.fnmatchcase` against the short branch name (`feature/x`): `*` matches any run of characters *including* `/`, `?` one character, `[...]` a set; matching is case-sensitive; a pattern without metacharacters is an exact name. The tool only *reads* Git configuration; it never writes it (the only config change in any mode is Git itself removing `branch.<b>.*` as part of `git branch -d`).

Exit status: `0` success / nothing to do / preview / user declined; `1` operational failure (not a repo, Git missing/old, Git error, refresh failure, undetermined base under `--apply`, non-interactive `--apply`, any skipped-at-revalidation or failed deletion); `2` usage error (Click default: bad option, conflicting options, unknown/ambiguous remote or base).

### D6. Remote and merge-base selection

**Remote.** Explicit `--remote` wins; otherwise the sole remote; otherwise exit 2 listing remotes. *Alternatives:* prefer `origin` when present (assumes a convention the brief explicitly forbids relying on); use the current branch's upstream remote (implicit and surprising when on a branch that tracks a fork).

**Base strategies compared:**

| Strategy | Verdict |
|---|---|
| `refs/remotes/<r>/HEAD` (remote's default branch as last recorded locally) | **Default for offline preview only**, labelled *unverified*. It is *not* reliably kept current: `fetch.followRemoteHEAD` / `remote.<r>.followRemoteHEAD` default to `create`, which creates the symref when missing but never updates an existing one; `warn` only warns; `never` does nothing; only `always` follows changes. Older Git never touches it. |
| Explicit `--base REF` | **Supported**; must resolve unambiguously to `refs/heads/*` or `refs/remotes/*`. A raw SHA is rejected so "protect the base branch" stays meaningful. |
| Guess `main`/`master`/`init.defaultBranch` | Rejected — the brief forbids assuming names, and a wrong guess silently changes the merge verdict. `init.defaultBranch` is used only for *protection*. |
| Local default branch (e.g. local `main`) | Not default — often stale; allowed explicitly via `--base main`, with a report note that a local base is not refreshed. |
| Current `HEAD` (what `git branch --merged` does) | Not used as the base; misleading when on a feature branch. Used only as the secondary `-d` compatibility check (D7). |
| Ask the remote (`git ls-remote --symref <r> HEAD`) | **Used during `--refresh`/`--apply`** (see below). One extra round trip to the same remote; output contains no URLs. |

**Verification during refresh/apply.** After the scoped fetch, the tool runs `git ls-remote --symref --end-of-options <r> HEAD` (same timeout and environment as fetch). Without `--base`:

- remote advertises `ref: refs/heads/<b>` → base is the remote-tracking ref Git maps `refs/heads/<b>` to (must exist after the fetch; otherwise ambiguous). If local `refs/remotes/<r>/HEAD` exists and points elsewhere → **deletion disabled**, with the instruction `git remote set-head <r> --auto` (or pass `--base`). If the local symref is missing, the verified branch is used and the report says so.
- remote advertises no symref HEAD → deletion disabled; `--base` required.
- `ls-remote` fails → treated as a failed refresh (exit 1).

With `--base`, the base is the user's choice; the verified remote default-branch name (if advertised) is still added to the protected set. The tool never runs `git remote set-head` and passes `-c remote.<r>.followRemoteHEAD=never` to fetch so the refresh itself never rewrites the symref (harmless on Git < 2.48, which ignores the key). Offline preview stays offline: it never runs `ls-remote`.

If no base can be determined, the preview still classifies upstream state, shows merge status as unknown, and deletion is disabled with the fix printed.

### D7. Protection and deletion guarantees

Eligibility is the conjunction in the spec's *Deletion eligibility* requirement; any unknown input yields an `AMBIGUOUS` reason (fail closed). Decision order, first match wins, so each skipped branch shows its most fundamental reason: current branch → checked out in a worktree → rebase/bisect in progress → default branch → base branch → built-in/user protected → upstream state (none / local / other remote / ambiguous / active) → not merged into base → not merged into `HEAD` → candidate (or *potential* candidate when not refreshed).

**Why also require "merged into `HEAD`".** For a branch whose configured upstream ref no longer exists, `git branch -d` checks mergedness against `HEAD` (if the upstream ref exists it checks against that instead). A user on a stale local `main` would otherwise see candidates that Git then refuses. Pre-checking aligns the plan with what Git will accept and turns the refusal into an actionable skip reason.

**What Git's `-d` does and does not check.** It refuses a branch that is checked out in any worktree, or whose tip is not reachable from its upstream ref (if that ref exists) or else from `HEAD`. It does **not** know about the tool's separately selected base, and it does **not** verify that the tip is the one the user confirmed. Those two properties are provided only by the tool's revalidation (D9), which is not atomic with the deletion.

**Guarantee actually provided.** At the moment of revalidation, every branch about to be deleted had the confirmed tip, which was reachable from the confirmed base tip and the confirmed `HEAD` tip, and every other eligibility input was unchanged. At the moment of deletion, Git independently guarantees reachability from `HEAD` (or from the branch's upstream ref, if it reappeared). The confirmed oid is printed for every deletion so `git branch <name> <oid>` restores it.

**Never invoked:** `branch -D`, `branch --force`, `push`, `tag`, `clean`, `reset`, `checkout`/`switch`, `stash`, `update-ref`, `gc`, `remote set-head`, any config write. A test records every Git invocation made during an apply run and asserts subcommands ⊆ `{version, rev-parse, symbolic-ref, for-each-ref, config (read flags only), remote, worktree list, merge-base, fetch, ls-remote, branch -d}`.

### D8. Scoped refresh

```
git -c remote.<r>.followRemoteHEAD=never fetch --prune --no-prune-tags --no-tags \
    --no-recurse-submodules --no-write-fetch-head --no-auto-maintenance \
    --end-of-options <r>
git ls-remote --symref --end-of-options <r> HEAD
```

- An explicit remote argument means only that remote is contacted (`fetch.all` and remote groups do not apply). Its *configured* refspecs are used, so single-branch clones stay single-branch; branches outside the refspec are classified ambiguous, never candidates.
- `--no-tags` and `--no-prune-tags` override `fetch.pruneTags`, `remote.<r>.pruneTags` and `remote.<r>.tagOpt`. `--prune` only removes refs matching the refspec destinations, which the pre-flight restricts to `refs/remotes/<r>/`.
- Pre-flight (fail closed, before any network access): refuse if `remote.<r>.mirror` is true, if the remote has no fetch refspec, or if any positive refspec lacks a destination or has a destination outside `refs/remotes/<r>/` (e.g. `refs/tags/*:refs/tags/*`, which `--prune` *would* prune). Negative refspecs (`^…`) are allowed.
- Any non-zero exit, timeout, or Git-not-found during fetch or ls-remote ⇒ deletion disabled, exit 1. There is no partial-success path.
- *Alternative considered:* `git ls-remote --heads <r>` alone to verify absence without touching local refs. Rejected: the base ref would remain stale, so merges done remotely since the last fetch would be missed.

### D9. Apply flow, concurrency and failure handling

1. Resolve repository, remote and base inputs; run refresh pre-flight (D8).
2. Scoped fetch + remote HEAD verification; abort on failure.
3. Re-collect full state and classify with `refreshed=True`.
4. Print report and the exact deletion list (`name  short-oid`). If empty ⇒ exit 0.
5. If stdin is not a TTY ⇒ print "interactive confirmation required", exit 1, delete nothing.
6. `click.confirm("Delete N branches?", default=False)`; anything but yes ⇒ "No branches deleted", exit 0.
7. The confirmed context is the state collected in step 3: `HEAD` symbolic ref + oid, base ref + oid, and for each branch its tip and `branch.<b>.remote/merge` values.
8. For each confirmed branch: re-collect full state (read-only plumbing calls) and compare with the confirmed context — `HEAD` ref/oid, base ref/oid, branch tip, upstream config, upstream ref still absent, not checked out in any worktree, no rebase/bisect on it, protection rules, merged into base and `HEAD` (`merge-base --is-ancestor` on oids). Any difference ⇒ **skipped** with the specific reason.
9. `git branch -d --end-of-options <b>`; exit 0 ⇒ **deleted** (printed with confirmed oid); non-zero ⇒ **failed** with redacted stderr. Continue with the next branch.
10. Print `Deleted / Skipped / Failed` and `Summary: X deleted, Y skipped, Z failed`; exit 1 if `Y + Z > 0`.

**Residual race window (not atomic).** Between step 8's revalidation of a branch and step 9's `git branch -d` (typically a few milliseconds: one process spawn), another process can change state. What can happen in that window:

- The branch is moved to a different commit: Git deletes it only if the new tip is reachable from `HEAD` (or from the branch's upstream ref if that reappeared). Those commits stay reachable from that ref, but the deleted tip may differ from the printed confirmed oid, and the branch's reflog is lost.
- `HEAD` or the base moves: Git's check uses the *current* `HEAD`; the tool's base is not re-checked by Git.
- The branch is checked out in a new worktree: Git refuses (reported as failed).
- A ref lock is held: Git fails (reported as failed).

The tool cannot close this window without bypassing `git branch -d` (e.g. `git update-ref -d <ref> <old-oid>` is an atomic compare-and-delete but skips the merge check and leaves `branch.<b>.*` config), which the safety rules forbid. The documentation states this plainly; the tool is intended for interactive use, not concurrent automation.

Interrupts: `KeyboardInterrupt` during step 9 stops after the current Git call, prints the partial summary, exits 130.

### D10. Packaging compatibility and lint scope

Keep setuptools and the existing layout; add:

```toml
[project.scripts]
jwt-decode = "jwt_util:cli"
git-branch-cleanup = "git_branch_cleanup.cli:main"

[tool.setuptools]
py-modules = ["jwt_util"]
packages = ["git_branch_cleanup"]

[dependency-groups]
dev = ["pytest>=8", "ruff>=0.17,<0.18"]
```

`py-modules` and `packages` coexist under `package-dir = {"" = "src"}`; `src/cli/` remains unpackaged. `uv` installs the `dev` group by default for `uv sync`/`uv run`, and it never reaches wheel metadata. `uv tool install .` and `pipx install .` both build via PEP 517 from the same metadata; the existing `pipx install git+…` README instruction keeps working. `.idea/` is appended to `.gitignore`.

**Ruff.** Ruff is pinned to a minor series with an explicit `[tool.ruff.lint] select` so findings do not drift with Ruff's defaults. **No file exclusions are configured.** The mandatory gate for this change is scoped by path: `uv run ruff check src/git_branch_cleanup tests` and `uv run ruff format --check src/git_branch_cleanup tests`. Repository-wide `uv run ruff check .` / `ruff format --check .` are run separately and compared with the baseline recorded before implementation; the remaining findings (in `src/jwt_util.py` and `src/cli/tasks.py` only) are reported as technical debt for a future change.

### D11. Testing approach

- `tests/conftest.py` autouse fixture isolates Git completely: `HOME`, `XDG_CONFIG_HOME` → `tmp_path`; `GIT_CONFIG_GLOBAL` → a temp file with `user.name/email`, `init.defaultBranch=main`, `commit.gpgsign=false`; `GIT_CONFIG_NOSYSTEM=1`; `GIT_TERMINAL_PROMPT=0`.
- A repository builder fixture creates a bare "remote", a clone, and helpers to commit, push, delete remote branches, add worktrees, add a second remote, and squash-merge.
- **Self-protection guard:** every helper that runs the CLI or Git asserts its working directory resolves under the pytest temp root and not inside the dev-utils checkout.
- CLI tests use `CliRunner` with `monkeypatch.chdir(repo)`; subprocess tests (`python -m git_branch_cleanup`) with explicit `cwd` exercise real non-TTY stdin.
- Mocks only for: Git not found, Git too old, timeouts, `git branch -d` refusal, state changes between confirmation and deletion (a confirm hook), and TTY detection.
- Mutation-free preview is asserted by snapshotting all refs, `config --local --list`, the index bytes, `status --porcelain`, and the `logs/` tree.
- **Packaging tests are separate**: marked `@pytest.mark.packaging` and deselected by default (`addopts = "-m 'not packaging'"`), so the default suite needs only Git and the installed dev dependencies (no uv cache, pipx or network). They run explicitly with `uv run pytest -m packaging`: build the wheel, install it into a temp venv, run both commands outside the checkout. `uv tool install` and `pipx` checks are explicit verification commands using temporary tool directories, so the user's global tools (including an existing `jwt-decode`) are untouched.

## Risks / Trade-offs

- **[Squash-merged branches are never removed]** → Documented, with the manual alternative. Deliberate cost of never inferring merges.
- **[Stale local `HEAD` blocks otherwise-eligible branches]** → Skip reason tells the user to update the current branch; no automatic checkout or pull.
- **[Outdated `refs/remotes/<r>/HEAD`]** → Verified against the remote during refresh/apply; mismatch disables deletion with `git remote set-head <r> --auto` instructions. Offline preview labels it unverified.
- **[Single-branch / custom-refspec / mirror remotes]** → Branches outside the refspec are ambiguous; unsafe refspecs and mirrors refuse refresh.
- **[SSH prompts or slow remotes]** → 120 s timeout per network call; `GIT_TERMINAL_PROMPT=0` for HTTPS.
- **[Non-atomic revalidate-then-delete]** → Window documented precisely in D9; Git's `-d` still guarantees reachability from `HEAD`/upstream; confirmed oids printed.
- **[Ruff default drift]** → Pinned minor version and explicit rule selection.
- **[Pre-existing lint debt]** → Not hidden by exclusions; reported each time repository-wide checks run.

## Migration Plan

1. WIP `src/git_clean.py` (both versions), the WIP `pyproject.toml`/`uv.lock` and patches are backed up outside the repository before removal.
2. Implementation lands on `feat/git-branch-cleanup` in a few coherent commits.
3. Users reinstall: `uv tool install --reinstall .` or `pipx install --force .`. No data migration.
4. Rollback: reinstall the previous version; any deleted branch is restorable from the printed oid.

## Approved Decisions

1. **WIP `src/git_clean.py`** — replaced; removed from index and working tree after backups are verified. Neither it nor the backups are committed.
2. **Invoke `git_clean` task** — retired together with its `__main__` launcher (no consumers found). `py_lint` and `test` are untouched.
3. **Multiple remotes without `--remote`** — exit 2 with the remote list; no preference for `origin`; no mutation.
4. **Merged into base *and* `HEAD`** — required; `git branch -d` only; full revalidation before each deletion; non-atomic window documented (D9).
5. **Protection** — `--protect` and `branch-cleanup.protect` unioned with built-ins; configuration is read-only for the tool.
6. **Ruff** — mandatory gate scoped to the new package and tests; no exclusions; repository-wide findings reported as debt.
7. **Packaging** — separate `packaging` marker plus explicit verification commands; mandatory before completion.
8. **Declining** — exit 0; non-interactive `--apply` — exit 1.

## Open Questions

- Exact network timeout (120 s) and whether an environment override is worthwhile later.
