# Design

## Context

See proposal.md for motivation. Facts below were verified on 2026-12-24 (read-only).

**Target, `dev-utils`.** Branch `feat/repository-organizer` is identical to `main` at `687c605` (0 ahead, 0 behind, clean). PRs land as squash merges (no merge commits on `main`). Phase 1 (`complete-git-branch-cleanup`) is complete: 34/34 tasks, 157 tests pass (2 packaging tests deselected by default), scoped Ruff is clean, `uv lock --check` passes, and it was archived as a separate preparatory step to `openspec/changes/archive/2026-12-24-complete-git-branch-cleanup/`, creating `openspec/specs/git-branch-cleanup` (24 requirements) and `openspec/specs/tool-packaging` (4 requirements). Repository-wide Ruff debt is 20 findings, all in `src/jwt_util.py` (19) and `src/cli/tasks.py` (1). Packaging is setuptools with an explicit `packages` list (deliberately excluding `src/cli/`). Runtime deps: `click` 8.3.1, `pyjwt[crypto]`, `invoke`. Git 2.98, uv 0.14, Python 3.13.7 locally.

**Source, `scripts`.** `master` at `4c51609` (2019-03-18), 7 commits, all by the same author identity (two spellings of the name, one email). Clean apart from the untracked `MERGE_ASSESSMENT.md`. Not modified by this work.

**This machine.** `~/code` has 29 directories: 24 flat working trees (one is a linked worktree with a `.git` file), 5 plain directories, 0 hierarchical checkouts, no symlinks. `repo`, `repo1`, `dev-repo` and `rcd` resolve to nothing; no legacy `/usr/local/bin/repo` link; no `REPO_HOME` or `rcd` in shell startup files. fzf is installed via Homebrew.

## Goals / Non-Goals

**Goals:**
- Rebuild the organizer as `repo_organizer` with the behaviour in `specs/repository-organizer/spec.md`, on top of Phase 1's Git runner, with no new runtime dependency.
- Share one Git execution implementation between both tools without changing `git-branch-cleanup` behaviour.
- Make every mutation (clone, fast-forward) narrowly scoped, revalidated and testable in disposable repositories.

**Non-Goals:**
- Importing `scripts` history, editing the `scripts` repository, or moving any checkout.
- Unified `dev-utils` CLI, plugins, configuration files, parallel pulls, scheduling, TUI, GitHub API, credential or SSH management, CI, PyPI, tags.
- Changes to JWT or branch-cleanup features (only import paths change in branch-cleanup).
- Subset selection for `status`/`pull` (e.g. by path pattern) — a later change if needed.

## Decisions

### D1. Legacy functionality and defects

Verified against the source, independently of `MERGE_ASSESSMENT.md`.

| Legacy behaviour | Verified state | Disposition |
|---|---|---|
| Bare `repo` → `ls` (argparse default) | Works | Keep (Click group, `invoke_without_command`) |
| `repo ls`: `glob(f'{REPO_HOME}/*/*/*')` | Only depth 3; the `'~/code'` fallback is never expanded by `glob`, so the default lists nothing (works only when the shell expanded `~` in `export REPO_HOME=~/code`); hidden dirs skipped; output unsorted | Rebuild (D5) |
| `_is_git_folder`: any entry *ending* in `.git` | Matches `notes.git`, bare repos' parents, etc.; `os.listdir` raises on unreadable dirs and aborts | Exact `.git` validation (D5) |
| `repo clone` | `set_defaults(func=clone_project)` passes the argparse Namespace as `url` → `AttributeError`. Never reaches Git | Rebuild (D7) |
| Clone execution | `os.system` with interpolated URL/path (shell injection); exit status ignored; `mkdir -p` pre-creates the destination | Rebuild (D7) |
| URL parsing via `parse==1.11.1` | Three forms, exactly `host/owner/name.git`; nested groups mis-split; no `.git`-less or `ssh://` support | Std-lib parser (D7); 3 legacy vectors kept as tests |
| `repo pull` | `update_projects(args)` → `TypeError`. Never reaches Git | Rebuild (D8) |
| Pull logic (if it ran) | `os.chdir` per project; requires `git branch` output to equal `* master` (any second branch disqualifies); `diff-index HEAD` misses untracked files and fails on empty repos; unrestricted `git pull` (may merge or rebase per user config); `check_output` raises and aborts the batch; `decode('unicode_escape')` corrupts non-ASCII | Replace (D8) |
| `REPO_HOME` read at import time | Works but not per-invocation | Per-invocation (D5) |
| `rcd` alias appended to `~/.zshrc` by `make install`; unquoted `cd $(…)` | Breaks on spaces; repeated installs duplicate the line; global `/usr/local/bin/repo` symlink; hard-coded `#!/usr/local/bin/python3` | Opt-in documented function (D12) |
| Packaging: `setup.py` console script `repo1`, `Pipfile` (3.7), `.flake8`, `Makefile` | Obsolete | Not migrated |

**Assessment cross-check.** Confirmed: both routing crashes, tilde fallback, look-alike `.git` match, shell interpolation, `* master` comparison, untracked-file blind spot, batch abort, installation side effects, `repo1` name, Apache/BSD conflict, and that flat checkouts would be missed (now quantified: 24 of 24). Superseded: everything about the uncommitted `git_clean.py` draft, Invoke cleanup task and Typer/Plumbum (resolved by Phase 1); the proposed `repo branches` subcommand (shipped as `git-branch-cleanup`). Not adopted: moving everything into `src/dev_utils/` and relocating `jwt_util` (would change a public import path with no benefit), and the history-preserving subtree import (D2). Additional defects it missed: `unicode_escape` decoding, `diff-index` failing on unborn HEAD, `mkdir -p` pre-creating the clone target, unsorted output, and that an unrestricted `git pull` can create merge commits.

### D2. Migration and source-code provenance

| Criterion | 1. Subtree import (no squash) | 2. Selected commits, rewritten | 3. Clean reimplementation |
|---|---|---|---|
| Authorship/provenance | Original 7 commits become ancestors — **only if** the PR is merged with a merge commit. This repo squash-merges, which discards the imported ancestry entirely | Rewritten SHAs lose the link to the originals; same squash problem | Provenance recorded in docs and commit message (source repo URL, tip `4c51609`, author, date) |
| Licensing | Brings Apache-2.0 code and `LICENSE` into history; derived files keep Apache obligations | Same | No code copied; dev-utils remains MIT (D3) |
| Complexity | Subtree add + immediate deletion/rewrite of every imported file; special merge strategy for one PR | `filter-repo` tooling, conflict-prone | Lowest |
| Long-term value | ~90 lines of code, none of which survives unchanged (every module has a blocking defect) | Same | Tests and specs carry the knowledge forward |
| Obsolete artefacts | Imports `Pipfile.lock`, `setup.py`, `Makefile`, `.flake8` into history | Selectable | None |

**Decision (approved): option 3.** The `scripts` repository is a behavioural reference and a source of compatibility requirements only. No implementation or test code is copied; behaviour and test scenarios (including the three legacy URL forms) are re-created independently from the requirements in the spec. No Git history is imported and `git subtree` is not used. The original history remains intact and authoritative in `codespider/scripts`; the README carries a short acknowledgement linking it. If at any point copying original code seems necessary, implementation stops and the licensing implications are reported first.

### D3. Licensing discrepancy

Facts: `scripts/LICENSE` is the full Apache-2.0 text, added in `4401b12` (2019-03-17, "Initial commit", appendix placeholder unfilled, no `NOTICE`). `scripts/setup.py` (added `4c51609`, next day) declares `license='BSD'` and a BSD classifier. dev-utils is MIT (`Copyright (c) 2022 Karthikkannan Maruthamuthu`) and its `pyproject.toml` declared no licence metadata.

Decision (approved): dev-utils and the independently authored organizer remain MIT. Nothing is copied from `scripts`, so its Apache-2.0 terms do not attach. The README acknowledges the 2019 `scripts` project and links it. The Apache/BSD conflict inside `scripts` is documented here only and is not resolved or modified.

Packaging: add PEP 639 metadata `license = "MIT"` (SPDX expression) to `[project]`, raise the build requirement to `setuptools>=77` (first release supporting PEP 639 `license` expressions and `license-files`), and rely on setuptools' default `license-files` globs (which match `LICENSE`) so the MIT text ships in the wheel's `.dist-info/licenses/` and in the sdist. No licence classifiers are added (PEP 639 forbids combining them with an expression). Verified by the packaging tests (`License-Expression: MIT`, `License-File: LICENSE`).

### D4. CLI naming and compatibility

- **`repo`** (approved) is free on this machine (`type -a` finds nothing; Homebrew's `repo` formula is not installed). Google's Android **Repo** tool installs an executable of the same name (Homebrew `repo`, Debian/Ubuntu package `repo`, or a manual `~/bin/repo`); with both installed, `PATH` order decides silently. The README documents the conflict and how to check resolution with `type -a repo`. No `repo1`, `dev-repo` or other aliases.
- Python package name `repo_organizer`, not `repo`, so it can never shadow or be shadowed by the legacy `repo` package that `scripts/setup.py` installs.
- Global options precede the subcommand (`repo --root X ls`), Click group semantics; documented. `--null`/`-0` is an `ls` option; bare `repo` uses `ls` defaults.

### D5. Repository root, discovery and layouts

- **Root** (`config.py`): `--root` → `REPO_HOME` (empty = unset) → `~/code`; `Path.expanduser()`, made absolute against the current directory and lexically normalised, *not* symlink-resolved, so output paths look like the user's root (e.g. `/Users/x/code/...`). The resolved real path is used only for confinement and de-duplication. The root must exist, be a readable directory and not itself be a working tree, otherwise exit 2 naming the source of the setting. No subcommand creates the root (clone included — a typo like `~/cdoe` must not silently create a tree).
- **Walk** (`discovery.py`): iterative `os.scandir`, depth-bounded at 5, no Git processes, never follows directory symlinks for descent. A directory is a working tree if it contains `.git` that validates as in the spec (filesystem-only checks equivalent to Git's own "is this a git dir" test: `HEAD` plus `objects/` or `commondir`; `.git` files must point at an existing gitdir with `HEAD`). Working trees and bare repositories (`HEAD` + `objects/` + `refs/` directly inside) stop descent. Pruned: hidden names, `node_modules`, `__pycache__`, `site-packages`, `bower_components`, any directory containing `pyvenv.cfg`.
- **Why bounded recursion, not fixed depths.** Fixed depths {1, 3} would miss nested GitLab groups and any `<root>/<dir>/<repo>` grouping (`temp/`, `PyCharmHome/` exist today). Unrestricted recursion would wander into large non-repository trees. `MAX_DEPTH = 5` covers flat (1), hierarchical with 1–3 namespace segments (3–5) and ad-hoc grouping (2), and is the same bound clone enforces, so every clone is discoverable. Cost on this machine: 24 working trees stop at depth 1; only the 5 plain directories are walked further.
- **Layouts**: `auto` reports depths 1–5; `flat` depth 1 only; `hierarchical` depths 3–5 (shallower working trees are neither reported nor descended into). `auto` is the default for all subcommands; for clone it means flat (D7). The bound is the named constant `MAX_DEPTH = 5` in `discovery.py`; the README documents it and the 3-segment namespace limit.
- **Symlinks**: a symlink entry whose target validates as a working tree is a candidate, reported under its link path; never descended. De-duplicate by real path, preferring a non-symlink path, then sort order. Loops are impossible because symlinks are never traversed.
- **Errors**: `PermissionError`/`OSError` on a directory below the root → stderr warning, continue, exit status unaffected. Broken `.git` file → warning, not reported, not descended.
- **Ordering**: key = tuple of `(casefold(part), part)` per relative path component — locale-independent and stable.
- **Output**: written as bytes via `os.fsencode` so undecodable filenames round-trip; newline-containing paths are omitted with a warning unless `--null`.

### D6. Shared Git infrastructure

`src/git_branch_cleanup/git.py` is already neutral: `run_git` (argument list, explicit `cwd`, no shell, `stdin=DEVNULL`, UTF-8 + `surrogateescape`, `GIT_OPTIONAL_LOCKS=0`, `GIT_TERMINAL_PROMPT=0`, timeouts, `ok_codes`), the `GitFailure`/`GitError`/`GitNotFound`/`GitTimeout` hierarchy, `redact()`, `parse_version`/`check_version` (Git ≥ 2.36). Nothing in it refers to branches or deletion.

Decision: `git mv` it to `src/git_common/git.py` **verbatim** (so Git rename detection keeps its history), add `src/git_common/__init__.py`, and update the two importers (`git_branch_cleanup/cli.py`, `core.py`) and two test modules (`test_git.py`, `test_apply.py`). No re-export shim: the module was never a public interface, and a shim would be a second import path to maintain. No API changes are required by the organizer: clone runs with `cwd=<destination parent>`, timeouts are passed per call, and per-command configuration overrides are passed as `-c key=value` arguments.

Not shared: Phase 1's `_in_progress` (in `core.py`) attributes rebases/bisects to branches across all worktrees for deletion protection — a different question from "is an operation in progress in *this* worktree". The organizer gets its own ~20-line check of the worktree's own gitdir (`rev-parse --absolute-git-dir`: `MERGE_HEAD`, `rebase-merge/`, `rebase-apply/`, `CHERRY_PICK_HEAD`, `REVERT_HEAD`, `BISECT_LOG`). Coupling the organizer to branch-cleanup policy code would be worse than this small, separately tested function.

**Module layout:**

```text
src/
  git_common/__init__.py, git.py      # moved verbatim from git_branch_cleanup/git.py
  git_branch_cleanup/                 # unchanged except `from git_common.git import …`
  repo_organizer/
    __init__.py, __main__.py
    cli.py        # Click group, global options, exit-code mapping, rendering of reports
    config.py     # root + layout resolution and validation
    discovery.py  # filesystem walk; no Git
    urls.py       # pure URL parsing/validation -> CloneTarget(host, namespace, name)
    clone.py      # destination planning, confinement, staging, cleanup
    state.py      # per-repo local state via Git plumbing (shared by status and pull)
    status.py     # status rows + summary
    pull.py       # eligibility, fetch, revalidate, fast-forward, outcomes
  jwt_util.py                         # untouched
```

### D7. Clone

- `urls.py`: `urllib.parse.urlsplit` for `https`/`ssh`; a narrow scp-like matcher (no `://`, `[user@]host:path`) for shorthand. Host must match a DNS-name/IPv4 pattern (IPv6 literals unsupported). Port and user dropped from the destination; password, query, fragment rejected; segment rules per spec. `http`, `git`, `file`, `ext` and anything else rejected — `git://` and `http://` are unauthenticated, and local paths have no host to organise by.
- **Destination (approved change)**: `auto` and `flat` → `<root>/<name>`; `hierarchical` → `<root>/<host>/<ns…>/<name>` with 1–3 namespace segments (`MAX_NAMESPACE_SEGMENTS = 3`, consistent with `MAX_DEPTH = 5`). `auto` deterministically means flat because all 24 existing checkouts are flat; it never inspects existing directories to guess. A flat collision exits 1 and suggests `--layout hierarchical`; it never falls back automatically.
- **Confinement**: walk existing components below the root with `lstat`; reject non-directories, symlinks resolving outside the real root, and components that are working trees; then check `realpath(final parent) / name` is inside the real root; `lexists(destination)` → exit 1.
- **Reservation + staging (closes the rename race)**:
  1. Create missing parents one at a time with `mkdir(exist_ok=False)`, recording those created.
  2. **Reserve** the destination with `os.mkdir(destination)` — atomic; `EEXIST` means someone else owns that path → exit 1 without touching it.
  3. `tempfile.mkdtemp(prefix=".repo-clone-", dir=parent)` (hidden → ignored by discovery; same filesystem → atomic rename) and run `git -c submodule.recurse=false clone --quiet --end-of-options <url> <staging>/<name>` (Git creates the leaf with normal umask permissions, unlike the 0700 `mkdtemp` directory).
  4. `os.rename(<staging>/<name>, destination)`. POSIX `rename` of a directory onto an *empty* directory replaces it atomically; the only empty directory there is our own reservation. If another process has put anything into the reservation, `rename` fails (`ENOTEMPTY`/`EEXIST`); if it was replaced by a file or symlink, it fails (`ENOTDIR`). Either way the clone fails and nothing foreign is replaced.
  5. On any failure or `KeyboardInterrupt`: `shutil.rmtree(staging)` (symlink-safe in 3.13), `rmdir` the reservation (only succeeds if still empty), and `rmdir` recorded parents in reverse order, ignoring "not empty".
  - **Residual limitation (documented, not hidden)**: a process that deletes our reservation and creates its own *empty* directory in its place between steps 2 and 4 would have that empty directory replaced. This requires actively removing a directory this run created; no non-empty path and no pre-existing path can be replaced. Platform `RENAME_NOREPLACE`/`RENAME_EXCL` primitives are not used because they are not exposed by the standard library and would need per-platform `ctypes` code.
- **Timeout**: clone gets its own constant (`CLONE_TIMEOUT`, 30 min) because `NETWORK_TIMEOUT` (120 s) is too short for large repositories. HTTPS never prompts (`GIT_TERMINAL_PROMPT=0`); SSH may prompt on the TTY via the user's own SSH setup, which is intended.
- **Output**: stdout gets the destination path only; stderr gets `Cloning <redacted url> into <path>`.

### D8. Safe update semantics (`state.py`, `pull.py`)

Per repository, all Git calls with `cwd=<repo>`:

1. **Inspect (local)**: `rev-parse --absolute-git-dir`; `status --porcelain=v2 --branch -z --untracked-files=normal --ignore-submodules=none` (explicit flags beat `status.showUntrackedFiles`); `for-each-ref --format=%(upstream)%00%(upstream:remotename) refs/heads/<B>` (Git maps `branch.<B>.merge` through the remote's configured refspecs, so `%(upstream)` is exactly the tracking ref the configuration owns); `symbolic-ref -q refs/remotes/<R>/HEAD`; `config --get remote.<R>.url` and `config --bool remote.<R>.mirror`; in-progress files in the gitdir. `status` uses the same data.
2. **Eligibility** (spec "Pull eligibility" and "Unsafe remote configurations fail closed"): attached; non-empty; clean; no operation; `<R>` is a named remote (not `.`), not a mirror; cached `refs/remotes/<R>/HEAD` → `refs/remotes/<R>/<D>`; current branch name is `<D>`; `%(upstream)` is exactly `refs/remotes/<R>/<D>` (any other mapping — e.g. `refs/custom/*` — is skipped as a non-standard refspec) and exists. `--dry-run` stops here: no network.
3. **Verify remote default** (real pull only): `git ls-remote --symref --end-of-options <R> HEAD` with `NETWORK_TIMEOUT`. Parse `ref: refs/heads/<X>\tHEAD`. `X != D` or no symref line → `SKIPPED` ("remote default is X, cached is D; run `git remote set-head <R> --auto`" / "remote did not report a default branch"). Git error/timeout → `FAILED`. The cached symref is never modified.
4. **Scoped fetch**: `git fetch --quiet --no-tags --no-prune --no-recurse-submodules --no-write-fetch-head --refmap= --end-of-options <R> +refs/heads/<D>:refs/remotes/<R>/<D>`. The explicit refspec writes only the single upstream tracking ref; `--refmap=` (empty) disables Git's "opportunistic" application of `remote.<R>.fetch`, so even a hostile configured refspec such as `+refs/heads/*:refs/heads/*` is not applied; `--no-tags` overrides `remote.<R>.tagOpt`; `--no-prune` overrides `fetch.prune`/`fetch.pruneTags`; `--no-recurse-submodules` overrides `fetch.recurseSubmodules`. The `+` mirrors the default refspec so a force-pushed upstream is fetched and then classified as diverged rather than producing an opaque fetch error.
5. **Revalidate**: repeat step 1; require same branch, same HEAD oid, same upstream ref, same `remote.<R>.url` (remote still exists), clean, no operation. Otherwise `FAILED` ("changed during update"), untouched.
6. **Decide** with `U = rev-parse --verify refs/remotes/<R>/<D>^{commit}` and `H`: `U == H` → `UNCHANGED`; `merge-base --is-ancestor U H` → `UNCHANGED (ahead N)`; `merge-base --is-ancestor H U` → step 7; otherwise `FAILED` ("diverged: ahead N, behind M", via `rev-list --left-right --count`).
7. **Update**: `git -c submodule.recurse=false merge --ff-only --no-overwrite-ignore --no-autostash --quiet --end-of-options <U-oid>` — merging the *oid*, not a ref name. `--ff-only` overrides `merge.ff`/`pull.ff`; `pull.rebase` is irrelevant because `git pull` is never invoked. `--no-overwrite-ignore` makes Git treat ignored files like untracked ones in the fast-forward checkout, so an incoming tracked file at an ignored path aborts the merge with no change; this is covered by a test against the installed Git (≥ 2.36 supports the option; if the test ever showed Git overwriting the file, a preflight `ls-files --others --ignored --exclude-standard` vs `diff --name-only --diff-filter=A H U` intersection check would be added and documented). Verify `HEAD == U` → `UPDATED <H>..<U> (N commits)` with full IDs; otherwise `FAILED`.

**Recovery** (documented, not automated): the report's `<old>` ID is authoritative — `git -C <repo> reset --keep <old>` restores the pre-update commit while refusing to discard local changes. `HEAD@{1}` is not used in documentation because later Git operations shift the reflog.

**Hooks**: hooks configured in a repository (e.g. Git LFS `post-merge`) run as with plain Git; disabling them would break LFS checkouts. The README states that `repo pull` can execute repository hooks and should be used only on trusted repositories.

Multiple worktrees of one repository are processed independently.

**Interruption**: `KeyboardInterrupt` is caught in the batch loop; `subprocess.run` has already terminated the child (Git also receives SIGINT as part of the foreground process group and releases its locks). The in-flight repository is reported `INTERRUPTED`, the report and `N not processed` are printed, exit 130. Sequential execution only.

### D9. Status

Rows from `state.py`. Branch: name, `(detached)`, or the unborn branch name. State precedence and Tracking vocabulary per spec. Columns are padded with spaces from computed widths (`len`; East-Asian wide characters may misalign — acceptable without a rendering dependency). Summary: `Summary: N repositories, C clean, D not clean, E errors` plus `Tracking reflects each repository's remote-tracking refs as of its last fetch; nothing was fetched.` Read-only: no fetch; `GIT_OPTIONAL_LOCKS=0` (from `run_git`) stops `git status` from rewriting the index.

### D10. Error handling and exit codes

| Exit | Meaning | Examples |
|---|---|---|
| 0 | Success; skips allowed | `ls` incl. empty root or unreadable subdirectories (warned); `pull` with only skips; `--dry-run` |
| 1 | An operation/inspection failed | `pull` has any `FAILED`; `status` has any `error` row; clone Git failure/timeout; destination exists or unsafe; Git missing or < 2.36 |
| 2 | Invalid invocation or configuration; nothing touched | Click usage errors; bad `--layout`; root missing/not a dir/unreadable/is a repo; rejected clone URL; namespace-less URL in hierarchical layout |
| 130 | Interrupted | SIGINT in any subcommand |

Expected failures are `GitFailure` or organizer-specific exceptions caught in `cli.py` and printed as one redacted line on stderr; no tracebacks. Reports (`ls`, `status`, `pull`) go to stdout; everything else to stderr.

### D11. Packaging and installation

`pyproject.toml`: add `repo = "repo_organizer.cli:main"`; add `license = "MIT"` and `requires = ["setuptools>=77", "wheel"]` (D3); `packages = ["git_branch_cleanup", "git_common", "repo_organizer"]` (explicit list kept so `src/cli/` stays out; `find` would pick it up). `py-modules = ["jwt_util"]` unchanged. No dependency changes; `uv lock --check` must still pass (the lockfile records no package list, so it should not change — verify). `tests/test_packaging.py` is extended in place (same `packaging` marker, same copy-and-build fixture): three console scripts, wheel-contents assertions, `repo --root <tmp> ls` and module-location checks in the isolated venv. `uv tool install .` and `pipx install .` are verified manually with temporary `UV_TOOL_DIR`/`UV_TOOL_BIN_DIR` and `PIPX_HOME`/`PIPX_BIN_DIR`, plus a temporary `HOME` to prove no shell file changes — as in Phase 1. Python 3.13+ kept. The user's real tool environment is never touched: no `uv tool install` or `pipx install` against the normal `UV_TOOL_DIR`/`PIPX_HOME` during implementation; real installation steps are documented for later.

### D12. Shell navigation

README-only function (no installer), valid in Bash and Zsh:

```sh
rcd() {
  if ! command -v fzf >/dev/null 2>&1; then
    printf 'rcd: fzf is required (https://github.com/junegunn/fzf)\n' >&2; return 1
  fi
  local list dir
  list=$(repo ls) || return
  [ -n "$list" ] || { printf 'rcd: no repositories found\n' >&2; return 1; }
  dir=$(printf '%s\n' "$list" | fzf --height 40% --reverse --query "$*") || return 0
  [ -n "$dir" ] && cd -- "$dir"
}
```

Quoted throughout (spaces), cancellation returns before `cd`, empty list and missing fzf handled. Placed between README markers so a test can extract and execute the exact documented text under both shells with a stub `fzf`. Newline-containing paths are already excluded by `repo ls`.

### D13. Test isolation and regression strategy

- **Reuse**: the autouse `isolated_git` fixture (temporary `HOME`, `GIT_CONFIG_GLOBAL`, `GIT_CONFIG_NOSYSTEM`, cleared `GIT_*`), the `guard()` path check and `make_repo`. Add organizer fixtures (`code_root`, tree builders for flat/hierarchical/worktree/bare/symlink cases, a `run_repo` runner using Click 8.3's separate `result.stdout`/`result.stderr`) in a plain helper module registered from `tests/conftest.py` (a second `conftest.py` in a subdirectory would clash with the `from conftest import …` imports Phase 1 uses). `REPO_HOME` is cleared by the fixture.
- **No network**: clone and pull tests use local bare remotes. HTTPS/scp URLs are mapped to local paths with `url.<path>.insteadOf` in the isolated global config, so production code needs no test hooks and still validates real-looking URLs. SSH authentication failures and hanging transports are simulated with a `core.sshCommand` stub script; timeouts are shortened by monkeypatching module constants.
- **End-to-end**: every subcommand runs in-process through the Click group *and* out-of-process via `python -m repo_organizer` (catches the routing class of defect that broke the legacy tool); the packaging test runs the installed `repo` script.
- **Read-only proof**: a snapshot helper (file content hashes + mtimes, `for-each-ref`, index bytes, config) asserts `ls`, `status` and `pull --dry-run` change nothing.
- **Mutation allow-list**: record every `subprocess.run` argv during a mixed `pull` batch and during `clone`; assert subcommands ⊆ the spec list and forbidden flags never appear.
- **Regression for Phase 1**: the move in D6 lands in its own task with only import-line edits to existing tests; the full existing suite (157 tests, including the apply allow-list test) must pass unchanged in count before any organizer code is added, and again at the end.
- **Platform**: tests use POSIX features only (chmod 000, symlinks, bash/zsh); `chmod 000` tests are skipped when running as root. macOS and Linux are both supported; this change has no CI, so Linux is verified only if run manually (noted in tasks).

### D14. Migration and rollback strategy

1. The Phase 1 archive is committed separately from Phase 2 artefacts.
2. Implement on `feat/repository-organizer` in task order; D6's refactor first, gated by the Phase 1 suite, in its own commit.
3. Verification uses only disposable repositories and temporary tool/pipx directories. The only command run against `~/code` is the filesystem-only `repo ls`. No real `repo pull`, clone of a real remote, or install into the user's tool environment.
4. Later, by the user (README): `uv tool install --force .` (or `pipx install --force .`) from the checkout to replace the current install; legacy users remove a `/usr/local/bin/repo` link only if it points at `scripts/main.py`, replace any `alias rcd=…` with the documented function; `REPO_HOME` keeps working; `repo1` and `parse` are gone. On this machine no legacy artefacts exist.
5. **Rollback**: reinstall the previous revision (`uv tool install --force git+https://github.com/codespider/dev-utils.git@687c605`) or revert the squash commit. No repository is ever moved, so there is no data migration to undo. A fast-forward performed by `repo pull` is undone per repository with `git -C <repo> reset --keep <old>` using the ID from the report.

## Risks / Trade-offs

- [Android Repo installed later shadows or is shadowed by `repo`] → documented `type -a repo` check; one-line rename to `dev-repo`.
- [Flat clones of same-named repositories from different hosts collide] → clear error suggesting `--layout hierarchical`.
- [Depth bound 5 misses deeper groupings; namespace limited to 3 segments] → explicit errors at clone time; bound is a single constant.
- [Filesystem-only working-tree detection accepts a structurally valid but corrupt repository] → `status`/`pull` surface it as an error row; `ls` stays fast and Git-free.
- [`refs/remotes/<R>/HEAD` missing in older or hand-made clones → many skips] → skip reason includes the exact remedy command.
- [Reservation deleted and replaced by another empty directory mid-clone] → documented residual case; only an empty directory can be affected.
- [Repository hooks run during bulk updates] → documented trust requirement.
- [Remote default verification adds one network round-trip per repository] → acceptable for sequential personal use.
- [SSH prompts during bulk pull] → user's own SSH agent configuration; HTTPS never prompts. `BatchMode` is not forced because it would override the user's `GIT_SSH_COMMAND`.
- [No CI, Linux untested automatically] → manual Linux run recommended before relying on it there.
- [Clean reimplementation loses commit-level ancestry] → provenance links; original history stays in `scripts`.

## Approved decisions (2026-12-24)

1. Command `repo`; no `repo1`, `dev-repo` or aliases; Android Repo conflict documented with `type -a repo`.
2. Clean reimplementation; no history import, no subtree, no copied code or tests; README acknowledgement.
3. MIT retained; `license = "MIT"` (PEP 639), `setuptools>=77`, `LICENSE` shipped; `scripts` licensing untouched.
4. Clone default (`auto`) is **flat**; `hierarchical` explicit; flat collisions fail with a hierarchical suggestion.
5. `MAX_DEPTH = 5`, up to 3 namespace segments, named constants, documented.
6. Pull policy as in D8, plus remote-default verification, scoped fetch, `--no-overwrite-ignore`, commit-ID reporting, preserved hooks.
7. Clone restrictions as in D7, root must exist, reservation closes the rename race except the documented residual case.
8. `git.py` moved to `git_common` without a shim, in an isolated, regression-gated commit.
