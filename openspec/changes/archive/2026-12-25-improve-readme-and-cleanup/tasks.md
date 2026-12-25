# Tasks

Conventions:

- **Local** tasks are verified on the workstation. **Hosted** tasks (group 12) stay unchecked until they have been observed on GitHub.
- No change to `src/`, `pyproject.toml`, `uv.lock`, `.github/` or `.envrc`, except the owner-approved error-message text in `.github/workflows/audit.yml` (design.md R13). Never run `git-branch-cleanup --apply`/`--refresh`, `repo pull` or `repo clone` against real repositories; use disposable repositories and local bare remotes under `mktemp -d`.
- Installation checks use temporary `UV_TOOL_DIR`/`UV_TOOL_BIN_DIR` directories, never the real tool environment, PATH or shell files.
- Commits carry no tool attribution trailers.
- Owner decisions R1–R12 are in design.md section 0.

## 1. OpenSpec housekeeping

- [x] 1.1 Commit the already-performed `add-ci-quality-gates` archive on its own as `chore(openspec): archive CI quality gates change`. Verify: `git show --stat HEAD` lists only the archive renames and the main specs, and `openspec validate --all --strict` passes.
- [x] 1.2 Revise the proposal, design, spec deltas, tasks and README preview for R1–R12, then commit them as `docs(openspec): refine README and cleanup proposal`. Verify: `openspec validate improve-readme-and-cleanup --strict` passes.
- [x] 1.3 Capture the baseline before editing documentation: a copy of `README.md`, the default and packaging test counts, the wheel file list, and checksums of `src/`, `pyproject.toml`, `uv.lock`, `.github/workflows/*`, `.envrc` and `LICENSE` (in a temporary directory outside the repository). Verify: the files exist and both test runs pass.

## 2. Command guides

- [x] 2.1 Create `docs/repo.md`. It covers:
  - when to use `repo` and the root (`--root`, `REPO_HOME`, `~/code`);
  - discovery, search depth and exclusions; flat and hierarchical layouts;
  - `ls`, `status`, `clone` and the supported URL formats;
  - `pull`: eligibility, default branch detection, a missing remote HEAD, dirty, ahead and diverged checkouts, remote selection, network activity, fast-forward only, hooks, report and undo;
  - `pull --dry-run` (local checks only, no remote contact);
  - interruption and exit status;
  - `rcd` with fzf for Bash and Zsh: the only copy, with unchanged markers;
  - migrating from `old-repos/scripts`, with `4c51609` as the historical reference;
  - troubleshooting, including the Android Repo conflict;
  - a link back to `README.md`.

  Verify: every `repo` row of design.md section 5 maps to a section, and `rg 'codespider/scripts|last commit' docs` finds nothing.
- [x] 2.2 Create `docs/git-branch-cleanup.md`. It covers:
  - the preview (default and `--dry-run`, no remote contact), `--refresh` and `--apply`, clearly separated;
  - remotes, base, protected branches and patterns, and `branch-cleanup.protect`;
  - linked worktrees and the eligibility rules;
  - why some merged branches are kept, phrased as "when Git cannot establish ancestry" (R11);
  - confirmation, recovery, limitations, exit status and troubleshooting;
  - a link back to `README.md`.

  Label every `--apply` example as deleting. Verify: every branch-cleanup row of design.md section 5 maps to a section.
- [x] 2.3 Create `docs/jwt-decode.md`. It covers:
  - inspection compared with verification, claim validation and authorisation;
  - token input and the risks of passing a token as an argument;
  - the exact warning line;
  - verification, `--aud`/`--iss`, JWKS requirements, algorithms, key usage, RSA ≥ 2048 bits;
  - redirects, the size limit, timeouts and their limitations, proxies;
  - errors, `JWT_DECODE_DEBUG`, exit status and known limitations;
  - the `crit` and non-string `kid` behaviour, as current behaviour;
  - a link back to `README.md`.

  Use only `idp.example.invalid` in examples. Verify: every JWT row of design.md section 5 maps to a section, and there is no "Changes in this version" heading.
- [x] 2.4 Create `docs/development.md`. It covers:
  - prerequisites; cloning; `uv sync --locked`;
  - running the commands from the checkout (`uv run …`), and installing from a checkout (`uv tool install --python 3.14 .` plus `uv tool upgrade dev-utils` after `git pull`);
  - the quality gates, formatting, the default and packaging tests, and building;
  - offline compared with network commands;
  - the audit (the CI command), CI architecture, supported Python versions, the shell testing policy, the optional macOS workflow (no hosted pass claimed), Dependabot, the uv pin and repository settings;
  - the OpenSpec workflow (`openspec/` layout and validation);
  - optional `.envrc`;
  - troubleshooting.

  No pipx. Verify: the `developer-tooling` delta scenarios hold.

## 3. README

- [x] 3.1 Replace `README.md` with the content of `readme-preview.md`. Verify: the badge line is byte-identical to the baseline, the six required level-2 sections are present, `rg -n pipx README.md docs` finds nothing, and the line count is in the 120–180 editorial range (reported, not tested).
- [x] 3.2 Run every Quick Start command against a temporary root with flat and hierarchical checkouts, a disposable repository with a local bare remote, and a synthetic token. The `pbpaste` example is not run, so the owner's clipboard is never overwritten; it uses the same piped-stdin path as the `printf` example. Verify: the output matches the README description, and nothing changes (the refs, the working trees and `git status` are identical before and after).

## 4. Documentation tests

- [x] 4.1 Point `tests/test_repo_docs.py` at `docs/repo.md` for the `rcd` extraction, labels, exit codes, status header and NOTE, and clone URLs. Replace `test_existing_sections_preserved` with a single-copy `rcd` marker test. Verify: `uv run pytest tests/test_repo_docs.py -rs` passes with both bash and zsh run.
- [x] 4.2 Add `tests/test_docs.py` (standard library plus the existing click dependency, offline). It checks:
  - the required files exist and the README has its required sections;
  - the Tools table matches `[project.scripts]` and links to existing guides;
  - the README links to all four guides, and each guide links back;
  - relative links and anchors resolve outside code fences;
  - the CI badge;
  - the install commands use the declared distribution name and the canonical URL;
  - pipx and PyPI are not advertised;
  - the Quick Start contains no destructive or network command;
  - documented subcommands and long options exist in the click definitions;
  - the exact JWT warning and the other safety warnings are present;
  - each guide's exit-status table is correct;
  - the built-in protected branch names are present;
  - there is no stale `codespider/scripts` link;
  - `bash -n` passes on every `bash` block (bash resolved through `require_tool`).

  Verify: `uv run pytest tests/test_docs.py -rs` passes.
- [x] 4.3 Negative checks in a disposable copy of the repository, reverting after each:
  - a broken file link;
  - a broken anchor;
  - a missing Tools row;
  - an invented option;
  - a pipx line;
  - a second `rcd` copy;
  - a stale `codespider/scripts` link;
  - a `bash` syntax error;
  - a wrong exit code;
  - a removed JWT warning.

  Verify: each makes a test fail with a message naming the problem, and the real checkout is unchanged.

## 5. Packaging

- [x] 5.1 Add `recursive-include docs *.md` to `MANIFEST.in`. Extend the sdist test to require every tracked `docs/*.md`, and add a wheel test asserting no `docs/` or `SECURITY.md` entries, an unchanged package list and unchanged entry points. Verify: `uv run pytest -m packaging -rs` passes. Without the line, the new sdist assertion fails (checked in a disposable copy).
- [x] 5.2 Build from a clean copy (`git clone` of the branch into a temporary directory). Extract its sdist outside any repository, then run `uv sync --locked` and `uv run --frozen pytest -q -rs`. Build a wheel from the extracted sdist. Verify: the tests pass with no skips; the wheel file list equals the baseline list; the `METADATA` body starts with the new README; and the entry points are unchanged.

## 6. Installation verification

- [x] 6.1 In temporary uv tool directories, run the documented install from GitHub and run all three commands' `--help` from outside the repository. Then install from an older commit of a local `git+file://` clone that tracks a branch, advance the branch, and run `uv tool upgrade dev-utils`. Finally run `uv tool uninstall dev-utils`. Verify: the installed files match the new commit after the upgrade (version unchanged), the bin directory is empty after uninstall, and the checksums of `~/.zshrc`, `~/.bashrc` and the real `uv tool dir` listing are unchanged.

## 7. Repository hygiene

- [x] 7.1 Add `.DS_Store` and `.claude/` to `.gitignore` after confirming that no existing pattern covers them. Delete no local files. Verify: `git check-ignore -v --no-index .DS_Store .claude/x` reports `.gitignore`, and `git ls-files` lists no deleted files.

## 8. Local verification

- [x] 8.1 Run every gate: `uv lock --check`, `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src tests`, `uv run pytest -q -rs`, `uv run pytest -m packaging -rs`, `uv build`, `uv audit --locked --preview-features audit-command` (as in `audit.yml`), `openspec validate --all --strict` and `git diff --check`. Verify: all exit 0, and the test counts are recorded against the baseline.
- [x] 8.2 Confirm the scope. Verify: the baseline checksums of `src/`, `pyproject.toml`, `uv.lock`, the workflows, `.envrc` and `LICENSE` are unchanged; no new dependency; and `rg -n 'eyJ[A-Za-z0-9_-]{10,}\.' README.md docs` finds no JWT-like string.
- [x] 8.3 Check preservation. Walk design.md section 5 against the baseline README. Verify: every item is at its destination, or is one of the explicit removals (the "Changes in this version" list, pipx and the duplicate install snippets).

## 9. Commit and push

- [x] 9.1 Commit in logical conventional commits (guides, README, tests, packaging, ignore rules, verification record) and push `chore/improve-readme-and-cleanup` to `origin` with upstream tracking. Verify: `git status -sb` shows the branch in sync with `origin`, and the tree is clean.

## 10. Hosted verification and rendering review

- [ ] 10.1 After the owner opens a PR, observe a green `CI` run (Quality, both Linux test jobs with bash and zsh `rcd` on 3.14, Packaging, `CI result`).
- [ ] 10.2 Review on GitHub: the README and guides in light and dark mode and at a narrow width. Check that the badge renders, the tables fit, the code blocks are copyable, and every in-repository link and anchor works when clicked.

## Verification record (local, 2026-12-24)

Observed on `chore/improve-readme-and-cleanup` at the implementation commits, with uv 0.14.0 and Python 3.14:

- **Baseline (before documentation edits):** 778 default tests and 18 packaging tests passed. The wheel had 23 entries.
- **Gates (8.1):** all exited 0:
  - `uv lock --check`, `uv sync --locked`, `ruff check`, `ruff format --check`, `mypy src tests`;
  - `pytest -q -rs`: 826 passed, no skips (48 new in `tests/test_docs.py`; `tests/test_repo_docs.py` unchanged at 29);
  - `pytest -m packaging -rs`: 20 passed;
  - `uv build`;
  - `uv audit --locked --preview-features audit-command`: no known vulnerabilities in 19 packages;
  - `openspec validate --all --strict`: 8/8;
  - `git diff --check`.
- **Clean copy (5.2):**
  - A `git clone` of the branch built an sdist containing `docs/*.md`.
  - Extracted outside any repository, `uv sync --locked` then `uv run --frozen pytest -q -rs` gave 826 passed, no skips.
  - The wheel rebuilt from the sdist is identical in file list to the clean wheel and to the baseline wheel. The `entry_points.txt` is identical to the baseline. The `METADATA` body starts with the new README.
- **Scope (8.2):**
  - Checksums of `src/`, `pyproject.toml`, `uv.lock`, the three workflows, `.envrc` and `LICENSE` are identical to the baseline.
  - No dependency changes.
  - No JWT-like strings in the documentation.
- **Preservation (8.3):** 75 distinctive facts from the previous README were checked against the new README and guides. All are present; three are reworded ("No redirects", "One request, with no retries", repeated `--iss`). The removals are the "Changes in this version" list, the pipx instructions and the duplicate install snippets.
- **Examples (3.2):**
  - `repo ls`, `repo status`, `repo pull --dry-run` and `repo --root … --layout hierarchical ls` on a temporary root: output as documented, refs and working trees unchanged.
  - `git-branch-cleanup` (with and without `--dry-run`): refs unchanged.
  - `--refresh` pruned only the deleted upstream. A squash-merged branch was reported as `Contains unmerged commits`.
  - Non-interactive `--apply` deleted nothing and exited 1. Interactive `--apply` answered `y` deleted only the merged branch and reported `was <12-character commit>`. The guide's recovery example was corrected to the abbreviated ID.
  - `jwt-decode` `--file`, `<` and `printf |` printed the exact warning. `--raw` worked. A malformed token gave exit 1, `--jwks` without `--verify` exit 2, and the HS256 verify was refused before any fetch.
- **Installation (6.1):** in temporary `UV_TOOL_DIR`/`UV_TOOL_BIN_DIR`:
  - the documented GitHub install produced the three executables; each `--help` exited 0 from outside the repository;
  - `uv tool upgrade dev-utils` moved a `git+file://…@track` install from `f7d06a2` to `878bb1b` with the version unchanged at 0.1.0;
  - `uv tool uninstall dev-utils` emptied the bin directory;
  - `~/.zshrc`, `~/.bashrc` and the real `uv tool list` were unchanged.
- **Negative checks (4.3, 5.1):** each of these, made in a disposable clone, failed a test with a message naming the problem:
  - a broken link;
  - a broken anchor;
  - a missing Tools row;
  - an invented `--force` option;
  - a pipx line;
  - a second `rcd` copy;
  - a stale `codespider/scripts` link;
  - a bash syntax error;
  - a wrong exit code;
  - a removed JWT warning;
  - an extra console script;
  - removing `recursive-include docs` from `MANIFEST.in`.
- **Not verified locally:** hosted CI and GitHub rendering (group 10).
- **Not verified locally:** the macOS `pbpaste` example, which was not run so that the clipboard was not overwritten.
- **Owner-approved correction:** the error annotation in `.github/workflows/audit.yml` now points to `docs/development.md#dependency-auditing` instead of the README section that moved. Only the message text changed; the workflow's behaviour is unchanged.

## Workflow follow-up

- Owner follow-ups, not performed here:
  - enable private vulnerability reporting, then add `SECURITY.md` (design.md section 13);
  - enable Dependabot alerts and security updates;
  - set the GitHub description and topics;
  - protect `main` and require `CI result`;
  - enable automatic head-branch deletion;
  - delete the merged branches (design.md section 11);
  - optionally run the macOS workflow;
  - review Dependabot PRs #11 and #12.
- Archive `improve-readme-and-cleanup` after review and merge.
