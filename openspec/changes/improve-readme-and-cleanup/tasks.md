# Tasks

Conventions:

- **Local** tasks are verified on the workstation. **Hosted** tasks (group 12) stay unchecked until they have been observed on GitHub.
- No change to `src/`, `pyproject.toml`, `uv.lock`, `.github/` or `.envrc`. Never run `git-branch-cleanup --apply`/`--refresh`, `repo pull` or `repo clone` against real repositories; use disposable repositories and local bare remotes under `mktemp -d`.
- Installation checks use temporary `UV_TOOL_DIR`/`UV_TOOL_BIN_DIR` directories, never the real tool environment, PATH or shell files.
- Commits carry no tool attribution trailers.
- Owner decisions R1–R12 are in design.md section 0.

## 1. OpenSpec housekeeping

- [x] 1.1 Commit the already-performed `add-ci-quality-gates` archive on its own as `chore(openspec): archive CI quality gates change`. Verify: `git show --stat HEAD` lists only the archive renames and the main specs, and `openspec validate --all --strict` passes.
- [ ] 1.2 Revise the proposal, design, spec deltas, tasks and README preview for R1–R12, then commit them as `docs(openspec): refine README and cleanup proposal`. Verify: `openspec validate improve-readme-and-cleanup --strict` passes.
- [x] 1.3 Capture the baseline before editing documentation: a copy of `README.md`, the default and packaging test counts, the wheel file list, and checksums of `src/`, `pyproject.toml`, `uv.lock`, `.github/workflows/*`, `.envrc` and `LICENSE` (in a temporary directory outside the repository). Verify: the files exist and both test runs pass.

## 2. Command guides

- [ ] 2.1 Create `docs/repo.md`. It covers:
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
- [ ] 2.2 Create `docs/git-branch-cleanup.md`. It covers:
  - the preview (default and `--dry-run`, no remote contact), `--refresh` and `--apply`, clearly separated;
  - remotes, base, protected branches and patterns, and `branch-cleanup.protect`;
  - linked worktrees and the eligibility rules;
  - why some merged branches are kept, phrased as "when Git cannot establish ancestry" (R11);
  - confirmation, recovery, limitations, exit status and troubleshooting;
  - a link back to `README.md`.

  Label every `--apply` example as deleting. Verify: every branch-cleanup row of design.md section 5 maps to a section.
- [ ] 2.3 Create `docs/jwt-decode.md`. It covers:
  - inspection compared with verification, claim validation and authorisation;
  - token input and the risks of passing a token as an argument;
  - the exact warning line;
  - verification, `--aud`/`--iss`, JWKS requirements, algorithms, key usage, RSA ≥ 2048 bits;
  - redirects, the size limit, timeouts and their limitations, proxies;
  - errors, `JWT_DECODE_DEBUG`, exit status and known limitations;
  - the `crit` and non-string `kid` behaviour, as current behaviour;
  - a link back to `README.md`.

  Use only `idp.example.invalid` in examples. Verify: every JWT row of design.md section 5 maps to a section, and there is no "Changes in this version" heading.
- [ ] 2.4 Create `docs/development.md`. It covers:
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

- [ ] 3.1 Replace `README.md` with the content of `readme-preview.md`. Verify: the badge line is byte-identical to the baseline, the six required level-2 sections are present, `rg -n pipx README.md docs` finds nothing, and the line count is in the 120–180 editorial range (reported, not tested).
- [ ] 3.2 Run every Quick Start command against a temporary root with flat and hierarchical checkouts, a disposable repository with a local bare remote, and a synthetic token. This includes `pbpaste | jwt-decode` with a synthetic token on the clipboard, after which the clipboard is restored. Verify: the output matches the README description, and nothing changes (the refs, the working trees and `git status` are identical before and after).

## 4. Documentation tests

- [ ] 4.1 Point `tests/test_repo_docs.py` at `docs/repo.md` for the `rcd` extraction, labels, exit codes, status header and NOTE, and clone URLs. Replace `test_existing_sections_preserved` with a single-copy `rcd` marker test. Verify: `uv run pytest tests/test_repo_docs.py -rs` passes with both bash and zsh run.
- [ ] 4.2 Add `tests/test_docs.py` (standard library plus the existing click dependency, offline). It checks:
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
- [ ] 4.3 Negative checks in a disposable copy of the repository, reverting after each:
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

- [ ] 5.1 Add `recursive-include docs *.md` to `MANIFEST.in`. Extend the sdist test to require every tracked `docs/*.md`, and add a wheel test asserting no `docs/` or `SECURITY.md` entries, an unchanged package list and unchanged entry points. Verify: `uv run pytest -m packaging -rs` passes. Without the line, the new sdist assertion fails (checked in a disposable copy).
- [ ] 5.2 Build from a clean copy (`git clone` of the branch into a temporary directory). Extract its sdist outside any repository, then run `uv sync --locked` and `uv run --frozen pytest -q -rs`. Build a wheel from the extracted sdist. Verify: the tests pass with no skips; the wheel file list equals the baseline list; the `METADATA` body starts with the new README; and the entry points are unchanged.

## 6. Installation verification

- [ ] 6.1 In temporary uv tool directories, run the documented install from GitHub and run all three commands' `--help` from outside the repository. Then install from an older commit of a local `git+file://` clone that tracks a branch, advance the branch, and run `uv tool upgrade dev-utils`. Finally run `uv tool uninstall dev-utils`. Verify: the installed files match the new commit after the upgrade (version unchanged), the bin directory is empty after uninstall, and the checksums of `~/.zshrc`, `~/.bashrc` and the real `uv tool dir` listing are unchanged.

## 7. Repository hygiene

- [ ] 7.1 Add `.DS_Store` and `.claude/` to `.gitignore` after confirming that no existing pattern covers them. Delete no local files. Verify: `git check-ignore -v --no-index .DS_Store .claude/x` reports `.gitignore`, and `git ls-files` lists no deleted files.

## 8. Local verification

- [ ] 8.1 Run every gate: `uv lock --check`, `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src tests`, `uv run pytest -q -rs`, `uv run pytest -m packaging -rs`, `uv build`, `uv audit --locked --preview-features audit-command` (as in `audit.yml`), `openspec validate --all --strict` and `git diff --check`. Verify: all exit 0, and the test counts are recorded against the baseline.
- [ ] 8.2 Confirm the scope. Verify: the baseline checksums of `src/`, `pyproject.toml`, `uv.lock`, the workflows, `.envrc` and `LICENSE` are unchanged; no new dependency; and `rg -n 'eyJ[A-Za-z0-9_-]{10,}\.' README.md docs` finds no JWT-like string.
- [ ] 8.3 Check preservation. Walk design.md section 5 against the baseline README. Verify: every item is at its destination, or is one of the explicit removals (the "Changes in this version" list, pipx and the duplicate install snippets).

## 9. Commit and push

- [ ] 9.1 Commit in logical conventional commits (guides, README, tests, packaging, ignore rules, verification record) and push `chore/improve-readme-and-cleanup` to `origin` with upstream tracking. Verify: `git status -sb` shows the branch in sync with `origin`, and the tree is clean.

## 10. Hosted verification and rendering review

- [ ] 10.1 After the owner opens a PR, observe a green `CI` run (Quality, both Linux test jobs with bash and zsh `rcd` on 3.14, Packaging, `CI result`).
- [ ] 10.2 Review on GitHub: the README and guides in light and dark mode and at a narrow width. Check that the badge renders, the tables fit, the code blocks are copyable, and every in-repository link and anchor works when clicked.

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
