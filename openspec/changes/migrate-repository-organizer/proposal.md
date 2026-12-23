# Proposal

## Why

The 2019 repository organizer in the sibling `scripts` repository is the only tool that keeps local checkouts navigable, but it is effectively broken: `repo clone` and `repo pull` crash in argument routing before reaching Git, the unset-`REPO_HOME` fallback never expands `~`, discovery only sees `<host>/<owner>/<repo>` checkouts (all 24 repositories under `~/code` today are flat, so it would list none of them), clone runs shell-interpolated commands, and pull runs an unrestricted `git pull` that can create merge commits and aborts the batch on the first error. Phase 1 gave dev-utils a tested, safe Git execution layer and packaging infrastructure, so the organizer can now be rebuilt there as a reliable, offline-by-default, non-destructive tool.

## What Changes

- Add a new console command **`repo`** to the existing `dev-utils` distribution (no conflicting `repo` executable is installed on this machine; the potential clash with Google's Android Repo tool is documented). No `repo1` alias.
- Subcommands: `repo` (same as `repo ls`), `repo ls [--null]`, `repo status`, `repo clone <url>`, `repo pull [--dry-run]`. Global options `--root <dir>` and `--layout auto|flat|hierarchical`.
- Root precedence: `--root` → `REPO_HOME` → `~/code`, resolved per invocation; read-only commands never create directories.
- Discovery finds genuine Git working trees (`.git` directory or `.git` file, including linked worktrees) in flat (`<root>/<repo>`), hierarchical (`<root>/<host>/<namespace…>/<repo>`) or mixed layouts using a bounded, pruned walk that never descends into repositories, never follows symlinked directories, de-duplicates, excludes bare repositories and runs no Git processes. Existing checkouts are never moved.
- `repo ls`: one absolute path per line (or NUL-separated), sorted, no decoration; diagnostics on stderr.
- `repo clone`: strict standard-library URL parsing (HTTPS, `ssh://`, scp-like shorthand; the three legacy forms kept). **Flat destination `<root>/<repo>` by default** (`auto` and `flat`), matching the existing 24 flat checkouts; `--layout hierarchical` gives `<root>/<host>/<namespace>/<repo>`. A flat collision fails and suggests the hierarchical layout — layouts are never switched silently. Validated, root-confined destination; the destination is reserved atomically, the clone runs in an owned staging directory and is renamed onto the reservation, so nothing pre-existing is overwritten and failures clean up only what this run created. No shell, no credential handling, passwords in URLs rejected.
- **New** `repo status`: read-only, offline table of branch, working-tree state and locally known tracking state, with an explicit note that ahead/behind reflects the last fetch.
- `repo pull`: **replaces** the legacy behaviour with per-repository eligibility (attached HEAD on the remote's default branch, configured upstream, clean including untracked files, no operation in progress), verification of the remote's actual default branch with `git ls-remote --symref` (a stale cached `<remote>/HEAD` skips the repository; verification errors fail it), a fetch scoped to the single upstream branch (explicit refspec, no configured-refspec side effects, no tags, no pruning, no submodules; mirror or non-standard remotes fail closed), revalidation, and `git merge --ff-only --no-overwrite-ignore` only. Every update reports its original and resulting commit IDs for manual recovery. One repository's failure never stops the batch. `--dry-run` is fully local. Report lines `UPDATED`/`UNCHANGED`/`SKIPPED`/`FAILED`, summary, exit status 1 on any failure, 130 on interruption. Repository Git hooks run as usual; bulk updates are documented as for trusted repositories only.
- Opt-in `rcd` shell function (Bash/Zsh, optional fzf) documented in the README; nothing is written to shell startup files.
- **Refactor (no behaviour change)**: move the Phase 1 Git runner from `git_branch_cleanup/git.py` into a neutral `git_common` package used by both tools; Phase 1's full test suite is the regression gate.
- Packaging: three console commands instead of two; wheel gains `git_common` and `repo_organizer`; PEP 639 licence metadata `license = "MIT"` with the build requirement raised to `setuptools>=77`, and the MIT `LICENSE` shipped in the wheel and sdist; no new runtime dependencies (the legacy `parse` dependency is not adopted).
- Migration by **clean reimplementation** (approved): the `scripts` repository is a behavioural reference only; no implementation or test code is copied and no Git history is imported. Compatibility scenarios (including the three legacy URL forms) are re-created independently. dev-utils stays MIT; the README carries a short acknowledgement linking the original repository. The conflicting Apache/BSD declarations in `scripts` are left untouched.
- README: organizer documentation, exit codes, shell integration, migration guide and legacy behaviour differences; JWT and branch-cleanup sections preserved.

## Capabilities

### New Capabilities

- `repository-organizer`: Discovering, listing, cloning, inspecting and safely fast-forwarding local Git repositories under a configurable root with flat and hierarchical layouts, plus the documented shell navigation contract.

### Modified Capabilities

- `tool-packaging`: The distribution exposes exactly three console commands (`jwt-decode`, `git-branch-cleanup`, `repo`) instead of two; installation and isolated-run requirements cover `repo`; runtime dependency exclusions are extended; wheel contents and PEP 639 licence metadata are specified.

## Impact

- **New code**: `src/git_common/` (moved Git runner), `src/repo_organizer/` (`cli`, `config`, `discovery`, `urls`, `clone`, `state`, `status`, `pull`), new `tests/test_repo_*.py` modules and organizer fixtures.
- **Modified code**: `src/git_branch_cleanup/{cli,core}.py` and `tests/test_git.py`/`tests/test_apply.py` import paths only (`git_branch_cleanup/git.py` is moved, not duplicated).
- **Packaging**: `pyproject.toml` (`repo` script, `packages` list, `license = "MIT"`, `setuptools>=77`), `tests/test_packaging.py` (three commands, wheel contents, licence metadata). `uv.lock` unchanged except the project's own metadata, if at all.
- **Docs**: `README.md`.
- **Dependencies**: none added; Git ≥ 2.36 (already required by Phase 1). fzf optional.
- **Not affected**: `jwt-decode` behaviour, `git-branch-cleanup` behaviour and options, the sibling `scripts` repository, any repository on disk, shell startup files.
- **Out of scope**: see design.md Non-Goals (unified CLI, parallel pulls, history import, PyPI, CI, credential management, moving repositories).
