# Tasks

All decisions are recorded under "Approved Decisions" in `design.md`. Work happens on branch `feat/git-branch-cleanup`; WIP files are backed up outside the repository before removal.

## 1. Working-tree preparation and dependency cleanup

- [x] 1.1 With both WIP versions of `src/git_clean.py` backed up and checksum-verified outside the repository, remove `src/git_clean.py` from the index and working tree; verify `git status --porcelain` no longer lists it
- [x] 1.2 Remove the `git_clean` Invoke task and the `__main__` launcher that only runs it from `src/cli/tasks.py`, leaving `py_lint` and `test` unchanged; verify `git diff src/cli/tasks.py` shows removals only and `rg -n "git_clean|branch -D" src` returns nothing
- [x] 1.3 Remove `typer` and `plumbum` from `[project].dependencies`, keeping `invoke`, `pyjwt[crypto]` and `click`; add `[dependency-groups] dev = ["pytest>=8", "ruff>=0.17,<0.18"]`; verify the dependency diff against `HEAD` adds only the dev group
- [x] 1.4 Add `[tool.ruff]` (`target-version = "py313"`, no exclusions), `[tool.ruff.lint] select = ["E", "F", "I", "UP", "B", "BLE"]`, and `[tool.pytest.ini_options]` (`testpaths = ["tests"]`, `packaging` marker, `addopts = "-m 'not packaging'"`); record the repository-wide Ruff baseline with this configuration
- [x] 1.5 Regenerate the lockfile with `uv lock`; verify `uv lock --check` and `uv sync --locked` succeed and `uv tree` lists neither `typer`, `plumbum`, `rich` nor `shellingham`
- [x] 1.6 Append `.idea/` to `.gitignore`; verify `git status --porcelain` no longer shows `.idea/` and `.idea/` is untouched on disk

## 2. Package skeleton, entry point and test isolation

- [x] 2.1 Create `src/git_branch_cleanup/` (`__init__.py`, `__main__.py`, `cli.py`) with a Click command exposing `--dry-run`, `--refresh`, `--apply`, `--remote`, `--base`, `--protect`; add `packages = ["git_branch_cleanup"]` and the `git-branch-cleanup = "git_branch_cleanup.cli:main"` script; verify `uv run git-branch-cleanup --help` and `uv run jwt-decode --help` both exit 0
- [x] 2.2 Add `tests/conftest.py` with the autouse Git isolation fixture, a repository builder (bare remote, clone, commit/push/delete-remote-branch/worktree/second-remote/squash-merge helpers), and the guard rejecting any path outside the pytest temp root or inside the dev-utils checkout; verify fixture tests assert repos live under the temp root and the guard raises for the checkout path
- [x] 2.3 Implement option validation (`--dry-run` + `--apply` → exit 2; `--apply` implies refresh; no `--force`); verify tests cover the conflict, `--dry-run --refresh`, `--refresh --apply`, and `--force` → exit 2 with no Git mutation

## 3. Git execution helper

- [x] 3.1 Implement `git.py`: `run_git` (argument list, explicit `cwd`, no shell, `stdin=DEVNULL`, UTF-8 with `surrogateescape`, `GIT_OPTIONAL_LOCKS=0`, `GIT_TERMINAL_PROMPT=0`, timeouts) and `GitError`/`GitNotFound`/`GitTimeout`; verify tests cover success capture, non-zero exit diagnostics, missing executable, and timeout
- [x] 3.2 Implement `redact()` and apply it to every displayed stderr; verify unit tests for `https://user:pass@host`, `https://token@host`, `ssh://user@host`, and text without URLs
- [x] 3.3 Implement the Git ≥ 2.36 version check (exit 1 on failure); verify tests with mocked versions `2.35.1`, `2.36.0`, `2.98.0`, `2.39.3 (Apple Git-146)`

## 4. Repository, remote and base discovery

- [x] 4.1 Implement working-tree discovery; verify tests for repo root, nested directory, non-Git directory, bare repository, inside `.git`, empty repository, and detached HEAD, with correct exit statuses and no traceback
- [x] 4.2 Implement remote selection; verify tests for a sole remote named `upstream`, multiple remotes without `--remote` (exit 2, both listed, no mutation, also with `--apply`), unknown `--remote` (exit 2), and no remotes (preview runs, deletion unavailable)
- [x] 4.3 Implement offline base selection (`refs/remotes/<r>/HEAD`, labelled unverified; explicit `--base` limited to unambiguous branch/remote-tracking refs); verify tests for `origin/trunk`, missing remote HEAD with `origin/main` present (undetermined, not guessed), explicit `--base origin/release`, nonexistent base, raw SHA, and branch/tag name clash (exit 2)

## 5. State collection and eligibility policy

- [x] 5.1 Implement `RepoState` collection in `core.py` using only the plumbing in design D3; verify integration tests for active upstream, absent upstream, no upstream, `remote = .`, other remote, unmapped refspec, linked worktree checkout, and a linked worktree mid-rebase
- [x] 5.2 Implement pure `classify()` with the decision order and `Reason` enum from design D7; verify table-driven unit tests covering every reason, first-match ordering, unrefreshed → potential candidate, unknown base → no candidates, `--protect` patterns, `branch-cleanup.protect`, union of protection sources, `init.defaultBranch`, base-branch protection, and merged-into-base-but-not-HEAD
- [x] 5.3 Add end-to-end classification tests; verify merged, unmerged, squash-merged (kept), `develop` protected, current branch, worktree checkout, non-standard default `trunk`, commit subjects containing "gone"/"origin", and branch names `feature/añadir-π`, `fix/a.b_c+d`, `user/o'neil`
- [x] 5.4 Detect unattributable rebase/bisect state and disable deletion; verify a test with a corrupt `rebase-merge` directory expects deletion disabled with an explanation

## 6. Read-only preview and eligibility documentation

- [x] 6.1 Implement the report renderer and wire it to the default mode; verify tests assert repository path with `~`, current branch or `(detached HEAD)`, remote, base (verified/unverified/undetermined), refresh status, `Candidates` / `Potential candidates` / `Skipped` sections and `Summary: N candidates, M skipped`
- [x] 6.2 Add the read-only guarantee test (snapshot all refs, local config, index bytes, `status --porcelain`, `logs/` before/after default and `--dry-run`, including with an unreachable remote URL); verify snapshots are identical and exit status is 0
- [x] 6.3 Add a concise `git-branch-cleanup` README section (purpose, installation, examples, default preview, eligibility rules, protected branches with pattern syntax and combination rules, upstream disappearance vs merge status, squash merges, multi-remote behaviour), leaving the JWT section unchanged; verify `git diff README.md` shows no JWT changes

## 7. Scoped refresh and remote default branch verification

- [x] 7.1 Implement refresh pre-flight (mirror, missing refspec, destination outside `refs/remotes/<r>/`) and the scoped fetch from design D8; verify tests: tags survive with `fetch.pruneTags=true`, `refs/remotes/fork/*` untouched and unreachable `fork` irrelevant when refreshing `origin`, tag refspec and mirror refuse refresh with exit 1, and `--refresh` never deletes local branches
- [x] 7.2 Implement remote HEAD verification via `ls-remote --symref`; verify tests: verified base reported, outdated local `origin/HEAD` disables deletion without modifying the symref, missing local symref uses the verified branch, and explicit `--base` still works
- [x] 7.3 Report refresh status and failures; verify tests: successful refresh names the remote, unreachable remote exits 1 with redacted error, and potential candidates become candidates only after a successful refresh

## 8. Apply: confirmation, revalidation and deletion

- [x] 8.1 Implement the apply flow up to confirmation; verify tests: failed fetch shows no prompt and deletes nothing, declining (`n` and empty input) exits 0 deleting nothing, non-TTY stdin (`/dev/null` and piped `y`, via subprocess) exits 1 deleting nothing, and no candidates exits 0 without prompting
- [x] 8.2 Implement full per-branch revalidation against the confirmed context; verify tests where the confirm hook changes the branch tip, `HEAD`, the base, the upstream configuration, recreates the upstream ref, or checks the branch out in a new worktree — each affected branch is skipped and exit status is 1
- [x] 8.3 Implement deletion via `git branch -d --end-of-options` with deleted/skipped/failed reporting and exit status; verify tests: two deletions (exit 0), mocked refusal for one of two (exit 1, other deleted), branch `x;touch-pwned` deleted with no stray files, remote heads/tags and local tags unchanged, and `KeyboardInterrupt` → partial summary and exit 130
- [x] 8.4 Add the Git-subcommand allow-list test across a full apply run; verify no forbidden subcommand or flag appears
- [x] 8.5 Document confirmation, non-interactive behaviour, exit statuses, partial failures, the non-atomic window, and branch restoration in the README; verify documented exit codes match tests

## 9. Packaging verification and quality gates

- [x] 9.1 Add `tests/test_packaging.py` (marker `packaging`): build the wheel, check `entry_points.txt` and `METADATA`, install into a temp venv, run `git-branch-cleanup --help`, a preview in a disposable repo, and `jwt-decode` on an unsigned token, all outside the checkout; verify `uv run pytest -m packaging` passes and the default run deselects it
- [x] 9.2 Verify `uv tool install .` with temporary `UV_TOOL_DIR`/`UV_TOOL_BIN_DIR`, and `pipx install .` via `uvx pipx` with temporary `PIPX_HOME`/`PIPX_BIN_DIR`; confirm both commands run and the existing global `jwt-decode` is unchanged
- [x] 9.3 Run gates: `uv lock --check`, `uv sync --locked`, `uv run pytest -q`, scoped `ruff check`/`ruff format --check` on `src/git_branch_cleanup tests`, repository-wide Ruff baseline comparison, `uv build`, `git diff --check`; verify all mandatory gates exit 0 and the repo-wide findings are a subset of the baseline
- [x] 9.4 Run `openspec validate complete-git-branch-cleanup --strict`; verify it reports the change as valid

## Workflow follow-up

- Commit in coherent groups on `feat/git-branch-cleanup` and push with upstream tracking; no PR, merge, tag or archive yet.
- Archive the change after review.
- Separate follow-up change: bring `src/jwt_util.py` and `src/cli/tasks.py` into Ruff compliance.
