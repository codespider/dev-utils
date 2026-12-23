# Proposal

## Why

dev-utils has three unfinished, unsafe attempts at local branch cleanup: the Invoke task `git_clean` in `src/cli/tasks.py`, a staged Click version of `src/git_clean.py`, and an unstaged Typer/Plumbum rewrite of the same file. All three run `git fetch --prune` unconditionally, parse `git branch -vv` with substring matching (`"gone"`, `"origin"`), select **every branch whose line lacks the text "origin"** (local-only work, branches on other remotes, and even `main` on a non-`origin` remote), and then **force-delete** them with `git branch -D`. Running any of them can silently destroy unmerged work. The utility needs to be finished as a safe, predictable, testable command before any further tools or consolidation land in this repository.

## What Changes

- Add a new, independently installed console command **`git-branch-cleanup`** (deliberately not `git-clean`, which would collide with Git's own destructive `git clean`).
- Default invocation is a **read-only preview**: no fetch, no prune, no ref, config, index, or working-tree changes.
- Add `--refresh` (scoped fetch-and-prune of one remote, then preview), `--apply` (refresh → recalculate → show exact list → explicit confirmation → per-branch revalidation → `git branch -d`), `--base`, `--remote`, and a repeatable `--protect`. `--dry-run` is kept as an explicit alias for the default preview and cannot be combined with `--apply`.
- Eligibility is fail-closed and requires **all** of: an upstream configured on the selected remote, that upstream confirmed absent after a successful refresh, the branch tip an ancestor of the selected base, and none of the protection rules applying (current branch, any worktree checkout, default branch, base, `main`/`master`/`develop`/`development`, user-protected names, ambiguous state).
- Branch discovery uses Git plumbing (`for-each-ref`, `symbolic-ref`, `rev-parse`, `merge-base --is-ancestor`, `worktree list --porcelain -z`, `config`) through a small `subprocess` helper (argument lists only, no shell, explicit `cwd`, timeouts, credential redaction).
- During `--refresh`/`--apply` the remote's default branch is verified with `git ls-remote --symref`; an outdated or missing local `<remote>/HEAD` disables deletion unless `--base` is given (offline preview stays offline).
- Immediately before each deletion, the branch tip, `HEAD`, base, upstream configuration and absence, worktree usage, protection and merge status are revalidated against the confirmed state. Deletion is not atomic; the residual window is documented.
- Deletion uses only `git branch -d`; Git's refusal is respected and reported. No force option, no remote branch or tag deletion, no checkout, stash, reset, or clean.
- Partial failures produce a non-zero exit status and a summary of deleted, skipped, and failed branches.
- **Superseded WIP**: the staged/unstaged `src/git_clean.py` is replaced by the new `git_branch_cleanup` package (the file is removed only during implementation, after you confirm — it has never been committed).
- **Retire** the Invoke `git_clean` task in `src/cli/tasks.py` (it has no callers and is not packaged). The `py_lint` and `test` tasks are left untouched.
- **Revert the unstaged `typer` and `plumbum` dependencies** (they exist only for the unstaged rewrite; there are no other dependency changes in the working tree). Add a `dev` dependency group with `pytest` and `ruff`; regenerate `uv.lock` with uv. The mandatory Ruff gate is scoped to the new package and its tests; no files are excluded, and repository-wide findings are reported as existing debt.
- Add a pytest suite that uses only disposable repositories, local bare remotes, and temporary worktrees under `tmp_path`. Packaging tests (wheel build and isolated install) carry a separate `packaging` marker and are excluded from the default run.
- Update `README.md` with a concise `git-branch-cleanup` section; the JWT section is preserved.
- `jwt-decode` behaviour is unchanged.

## Capabilities

### New Capabilities

- `git-branch-cleanup`: Discovering, classifying, previewing, and safely deleting obsolete local Git branches in a single working tree, including the eligibility and protection policy, refresh semantics, confirmation, and failure reporting.
- `tool-packaging`: How dev-utils console commands are declared, built, and installed (`uv tool install .`, `pipx install .`) so that each command runs from an installed wheel without the source checkout.

### Modified Capabilities

(none — there are no existing specs in `openspec/specs/`)

## Impact

- **New code**: `src/git_branch_cleanup/` package (`__init__.py`, `__main__.py`, `git.py`, `policy.py`, `cli.py`), `tests/` directory with fixtures and integration tests.
- **Modified files**: `pyproject.toml` (script entry, packaging list, dependency revert, dev group, minimal Ruff/pytest config), `uv.lock` (regenerated), `README.md`, `src/cli/tasks.py` (remove `git_clean` task and its `__main__` launcher only).
- **Removed files**: `src/git_clean.py` (staged WIP, never committed; both versions backed up outside the repository).
- **Dependencies**: runtime unchanged from the last commit (`click`, `pyjwt[crypto]`, `invoke`); `typer`, `plumbum` and their transitive packages (`rich`, `shellingham`, `markdown-it-py`, `mdurl`, `pygments`, `typing-extensions`, `pywin32`) drop out of the lock. Dev-only: `pytest`, `ruff`.
- **System requirements**: Git ≥ 2.36 on `PATH` (for `git worktree list --porcelain -z`); macOS and Linux.
- **Pre-existing quality-gate failures** (not caused by this change; see design.md): `ruff check` reports 18 findings in `src/jwt_util.py` and 4 in `src/cli/tasks.py`; `ruff format --check` would reformat both files.
- **Version control hygiene**: `.idea/` is added to `.gitignore`.
- **Out of scope**: scripts-repo migration, repository cloning/listing/pulling, a unified dev-utils CLI, JWT changes, CI, shell completion/aliases, PyPI publishing, scheduled or multi-repository cleanup, and Invoke modernisation.
