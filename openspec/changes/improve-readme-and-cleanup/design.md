# Design: Improve the README and tidy the repository

See proposal.md for the motivation. The behavioural contracts are in `specs/`. The complete proposed README is in [`readme-preview.md`](readme-preview.md), in this directory.

Evidence labels used below: **[verified]** means observed in this session by running a command, reading source or tests, or a read-only GitHub API call; **[docs]** means taken from upstream documentation and not tested; **[recommendation]** means a proposal that needs review.

## 0. Revision after owner review (supersedes earlier sections where they differ)

The owner approved the implementation with these decisions. They take precedence over sections 3–14 below wherever they conflict:

| ID | Decision |
|---|---|
| R1 | README structure: `# Dev Utils`, CI badge, introduction, then `## Tools`, `## Installation`, `## Quick Start`, `## Documentation`, `## Development`, `## License`. There is no separate Safety section: the safety warnings live in the guides, and the README Quick Start is read-only. |
| R2 | The introduction text is the owner's wording, used verbatim. No separate personal paragraph, maintenance statement, roadmap or history. (This replaces O1 and O2.) |
| R3 | **uv is the only documented installer.** pipx is removed from all current user-facing documentation, and no other installer is added. Checkout and development installs move to `docs/development.md`. The commands are `uv tool install --python 3.14 git+https://github.com/codespider/dev-utils.git@main`, `uv tool upgrade dev-utils` and `uv tool uninstall dev-utils`. `uv tool update-shell` is mentioned only with a note that it edits shell configuration. |
| R4 | The Quick Start has no destructive, cloning, refreshing or network-verifying commands: `repo ls`, `repo status`, `repo pull --dry-run`; `git-branch-cleanup` and `--dry-run`; `jwt-decode` from a file or stdin. |
| R5 | `docs/development.md` is adopted (O4). |
| R6 | The "Changes in this version" list is removed where its content is covered by the guide (O5). |
| R7 | **`SECURITY.md` is deferred** (O3 = S3, because of the setting). Private vulnerability reporting was re-checked read-only during apply and is still `{"enabled": false}`. No link and no email address are published. The owner can enable it under *Settings → Code security → Private vulnerability reporting* and then add the policy from section 13. |
| R8 | `.gitignore` gains `.DS_Store` and `.claude/` (O6), after checking the existing patterns. |
| R9 | Branch deletions (O7) and GitHub metadata and settings (O8) are reported only, never performed. |
| R10 | JWT guide examples use `idp.example.invalid` (O9). The README has no verification example. |
| R11 | The git-branch-cleanup guide says that squash-merged and rebased branches are kept *when Git cannot establish ancestry*, not that they are always kept. |
| R12 | The guides link back to `README.md`. The tests also check that documented commands and long options exist, that pipx is absent, that the install commands use the distribution name and canonical URL, and that the safety warnings are present. |
| R13 | Owner-approved exception after implementation: `.github/workflows/audit.yml` changes only its findings error message, to reference `docs/development.md#dependency-auditing`. Triggers, permissions, steps and logic are unchanged. The README Tools row for `git-branch-cleanup` and the guide introduction say "whose upstream is gone and whose commits are already merged". |

## 1. Context

### 1.1 Branch and Phase 4 state [verified]

- The branch is `chore/improve-readme-and-cleanup` at `f7d06a2`, identical to `main` and `origin/main` (the PR #10 squash). It has no upstream yet. The working tree was clean at the start.
- PR #10 was merged at 2026-12-24T08:23Z. All 29 tasks of `add-ci-quality-gates` were checked, including group 11 (hosted runs observed). The push-to-`main` `CI` and `Dependency audit` runs for `f7d06a2` succeeded.
- These items are operational follow-ups, not implementation requirements, so they did not block archival:
  - no manual `macOS compatibility` dispatch yet;
  - Dependabot PRs #11 (click 8.5.1) and #12 (setuptools floor) are open;
  - the first scheduled audit has not run yet.
- **Archived:** `openspec/changes/archive/2026-12-24-add-ci-quality-gates/`. The sync changed:
  - new main specs `continuous-integration` (19 requirements) and `dependency-maintenance` (8);
  - `developer-tooling`: 4 ADDED requirements (documented CI; tool-dependent tests always collected; required tools in CI mode; `DEV_UTILS_REQUIRE_ZSH`);
  - `tool-packaging`: MODIFIED "Descriptive package metadata", which now requires `>=3.14`, the 3.14 and 3.15 classifiers only, and no `Operating System ::` classifier, and rejects 3.13.
  - No other spec changed. `openspec validate --all --strict`: 7/7 specs pass. These changes are uncommitted and kept separate from the Phase 5 files, so they can be committed on their own.

### 1.2 Current documentation inventory [verified]

| File | Lines | Content |
|---|---:|---|
| `README.md` | 565 | Title, badge, generic description; `jwt-decode` (L7–143); `git-branch-cleanup` (L145–231); `repo` (L233–430, including `rcd` and the migration from `scripts`); Development (L432–565, including CI, platforms, audit, Dependabot) |
| `LICENSE` | 21 | MIT, "Copyright (c) 2022 Karthikkannan Maruthamuthu" |
| `SECURITY.md`, `docs/` | — | absent |
| `MANIFEST.in` | 17 | `graft tests`, `include uv.lock`, prunes caches |
| `.envrc` | 1 | `layout uv` (direnv) |

### 1.3 Constraints from tests and specs [verified]

- `tests/test_repo_docs.py`:
  - reads `README.md`;
  - extracts `rcd` between `<!-- rcd:begin -->`/`<!-- rcd:end -->` and runs it under bash and zsh;
  - takes the "organizer section" by splitting on `## Repository organizer` and checks the pull labels, exit codes, summary line, status header and `status.NOTE`, and that the clone URLs parse;
  - `test_existing_sections_preserved` asserts the order JWT → branch cleanup → organizer.
- `tests/test_packaging.py` asserts that the wheel `METADATA` body starts with the first 200 characters of `README.md`, and that the sdist contains `README.md`, `LICENSE`, `uv.lock` and every `tests/*.py`.
- No test checks the CI badge. The `developer-tooling` requirement "Documented continuous integration" requires it.
- Specs that fix the layout:
  - `developer-tooling` "Documented development workflow": a Development section "at its end", plus the order scenario;
  - `developer-tooling` "Documented continuous integration": the detail in the README Development section;
  - `repository-organizer` "Repository hooks are preserved" ("The README SHALL state…") and "Documented shell navigation" ("The README SHALL document…").
  - `jwt-decoding` says only "Documentation SHALL warn…", which still holds after the move.

### 1.4 CLI behaviour checked against the help output and source [verified]

- `jwt-decode --help`, `git-branch-cleanup --help`, `repo --help` and `repo {ls,status,clone,pull} --help` all exit 0 in the dev environment.
- The help text matches the README. In particular:
  - global `repo` options come before the subcommand;
  - `repo ls -0/--null`;
  - `repo pull --dry-run` makes no network access;
  - `git-branch-cleanup --dry-run` cannot be combined with `--apply`;
  - `--raw/--pretty-time`.
- Facts in the source that the README does not state, to be added to the guides:
  - Git ≥ 2.36 is checked by both `repo` and `git-branch-cleanup` (`git_common.git.MIN_GIT_VERSION`);
  - the Git network timeout is 120 s (fetch and `ls-remote`, in both tools) and local Git commands time out after 30 s;
  - `repo clone` times out after 30 min;
  - discovery skips hidden directories, `node_modules`, `__pycache__`, `site-packages`, `bower_components` and any directory containing `pyvenv.cfg`.
- The `jwt-decode` constants match the README: 5 s per operation, 15 s response deadline, 1 MiB limit, RSA ≥ 2048 bits, and the exact warning `WARNING: Signature not verified. Do not trust these claims.`.

## 2. Goals / Non-Goals

**Goals:**
- A README that answers what, which commands, how to install and how to try each command safely, in about 180 lines.
- Detailed documentation in four plain Markdown guides, with each fact in one place.
- Tests that check documentation contracts (links, command coverage, labels, exit codes, the shell function) and not the layout.
- An sdist that still runs the default suite.
- A security policy and evidenced housekeeping.

**Non-Goals:**
- Any change to application behaviour, options, names, dependencies, the Python baseline, CI workflows or the version.
- Documentation tooling, a site, or PyPI-oriented link rewriting.
- Deleting branches or changing GitHub settings. Both are recommendations for the owner (sections 10–11).

## 3. Documentation architecture

```
Before                         After
README.md (565 lines)          README.md (~178 lines)
LICENSE                        LICENSE                       (unchanged)
                               SECURITY.md                   (new, if approved)
                               docs/
                                 repo.md                     (new)
                                 git-branch-cleanup.md       (new)
                                 jwt-decode.md               (new)
                                 development.md              (new)
MANIFEST.in                    MANIFEST.in                   (+2 lines)
tests/test_repo_docs.py        tests/test_repo_docs.py       (reads docs/repo.md)
                               tests/test_docs.py            (new: links, coverage)
tests/test_packaging.py        tests/test_packaging.py       (sdist/wheel doc checks)
.github/workflows/audit.yml   (error message text only; R13)
src/, other .github/ files, pyproject.toml, uv.lock, .envrc   (unchanged)
```

**Decision: adopt `docs/development.md`.**
- The current Development material is about 134 lines: setup, gates, network, CI architecture, platforms, audit runbook, Dependabot, the uv pin and repository settings. It is maintainer reference, not first-time usage.
- Keeping it would take the README to about 300 lines.
- The README keeps a 20-line Development section with the clone/sync/gate commands and a link.
- The `developer-tooling` delta splits the requirement on that line. The README section keeps the commands that the spec scenario lists, and the guide holds the rest.
- `CONTRIBUTING.md` is still excluded, as the spec already requires.

**Alternative considered:** a single `docs/README.md` index. It was rejected: four files with obvious names do not need an index, and the README command table already is one.

## 4. README editorial approach

The full text is in `readme-preview.md`. Its structure (178 lines):

1. `# dev-utils`, the CI badge (unchanged URL), the owner-supplied introduction, and the optional personal paragraph (owner decision O1).
2. Command table in the order `repo`, `git-branch-cleanup`, `jwt-decode`. Executables are in inline code and each row links to its "Guide". The table has three short columns, so it stays readable on narrow screens.
3. **Installation:**
   - one paragraph of requirements (Python 3.14, and Git 2.36 for two of the tools);
   - uv;
   - pipx;
   - a PATH note;
   - from a checkout;
   - package name versus executables;
   - Updating;
   - Uninstalling;
   - a one-line Android Repo collision note that links to troubleshooting.
4. **Quick start**, with one H3 per command:
   - `repo`: `ls`, `status`, `pull --dry-run`, `--root` (all read-only). It explains the root precedence, then gives `repo pull`/`clone` in prose and links to `rcd`.
   - `git-branch-cleanup`: preview, then `--refresh` (fetches, but changes no branches), then a separately introduced `--apply` block with the confirmation explained, plus the squash-merge caveat.
   - `jwt-decode`: stdin and `--file`; an explicit "does not verify" statement; one verification example.
5. **Safety:** five checked statements and the token-handling and security-report pointers.
6. **Development:** commands, `uv run <command>` for running from a checkout, a link to the guide, and the maintenance statement (owner decision O2).
7. **Licence:** one line, linking to `LICENSE`.

**Editorial rules:**
- British spelling in prose ("licence", "organise", "authorisation"). Command names, flags, output strings and Git terms stay as they are.
- Every fenced block has a language identifier (`bash`, `text`, or `sh` for `rcd`).
- Examples are copyable: no `<placeholder>` in shell code, because `<` and `>` are redirections. `$TOKEN`, `URL` and `DIR` appear only in prose or as variables.
- No emojis, no badges other than CI, no images.
- **Example domains:**
  - the Quick start uses `idp.example.com` (RFC 2606, reads naturally). If copied, the request fails harmlessly with a retrieval error;
  - the guides keep `idp.example.invalid` where an example must never resolve.
- The command table is ordered by everyday use, as the owner requested. The old order existed only because of when each command was built, and is not a behaviour.

**Statements checked for the Safety section** (each against spec requirements and source):

| Statement | Basis |
|---|---|
| Branch cleanup previews unless `--apply`; asks first; uses `git branch -d`; reports commits | `git-branch-cleanup` spec (preview read-only, confirmation, `-d` only, recovery IDs); `--help` |
| `repo pull` only fast-forwards clean checkouts on the default branch; never rebases, merges, resets, stashes or pushes | `repository-organizer` "Pull never performs destructive or unrelated operations", `merge --ff-only` |
| Hooks run; trusted repositories only | `repository-organizer` "Repository hooks are preserved" |
| `repo` never moves, deletes or reorganises checkouts; `clone` never overwrites | `repository-organizer` clone and discovery requirements; README L237, L313 |
| Inspection establishes nothing; verification is not authorisation; JWKS over HTTPS only | `jwt-decoding` spec; README L94–103 |
| Nothing is added to shell startup files | `tool-packaging` "No shell configuration changes"; `rcd` is opt-in |

## 5. Content migration table

Every block of the current README goes somewhere. "Guide" means the command's file under `docs/`.

| Current README (lines) | Destination | Notes |
|---|---|---|
| L1–3 title, badge | README | unchanged |
| L5 "Developer Utility scripts and tools" | — | replaced by the owner's introduction |
| L7–8 JWT summary | README table + jwt guide intro | |
| L10–13 pipx install via `uv python find` | README Installation | rewritten; pipx no longer depends on uv |
| L15–22 inspection, exact warning | jwt guide "Inspection"; README Quick start (summary) | exact warning text kept in the guide (tested) |
| L24–38 verification and comparison table | jwt guide "Verification" | table kept |
| L40–52 usage | README Quick start (subset); jwt guide "Usage" (full) | |
| L54–57 option notes (`--raw`, repeated `--iss`, conflicting flags, empty values) | jwt guide "Options" | `--pretty-time` named explicitly |
| L59–72 key requirements | jwt guide "Key requirements" | |
| L74–92 network limits | jwt guide "JWKS retrieval" | |
| L94–107 security limitations | jwt guide "Security limitations"; README Safety (two bullets) | includes "token input size is not limited" |
| L109–116 errors and `JWT_DECODE_DEBUG` | jwt guide "Errors and debugging" | the sensitive-data warning is kept |
| L118–124 exit status | jwt guide | |
| L126–143 "Changes in this version" | **removed** | Phase 3.5 release history. It is recorded in `openspec/changes/archive/2026-12-24-harden-jwt-decode/` and PR #9. The two current-behaviour facts in it (unknown `crit` and non-string `kid` are rejected even during inspection) move to the jwt guide "Inspection" |
| L145–149 branch cleanup intro, "not called `git-clean`" | branch guide intro | |
| L151–157 install from checkout | README Installation | duplicate removed |
| L159–167 usage | README Quick start (preview, `--refresh`, `--apply`); branch guide "Usage" (`--remote`, `--base`, `--protect`) | |
| L169–172 preview is read-only | branch guide; README Safety | |
| L174–179 eligibility | branch guide "Which branches are deleted" | |
| L181–189 protected branches and `branch-cleanup.protect` | branch guide "Protected branches" | |
| L191–194 squash/rebase kept | branch guide "Why some merged branches are kept"; README Quick start (one line) | also covers local-only branches, branches tracking other remotes and missing upstream |
| L196–200 base resolution | branch guide "Base branch" | |
| L202–206 remotes | branch guide "Remotes" | |
| L208–217 apply and confirmation; recovery | branch guide "Applying"; "Recovering a branch" | |
| L219–222 non-atomic caveat | branch guide "Limitations" | |
| L224–231 exit status | branch guide | |
| L233–237 repo intro | README table + repo guide intro | |
| L239–248 install + Android Repo collision | README Installation (one line) + repo guide "Troubleshooting" | duplicate install removed |
| L250–260 usage | README Quick start (read-only subset) + repo guide "Usage" | |
| L262–264 root | repo guide "Repository root"; README Quick start (one sentence) | |
| L266–279 layouts, discovery, `MAX_DEPTH`, exclusions, worktrees, symlinks | repo guide "Layouts and discovery" | exclusion list made explicit (1.4) |
| L281–283 `repo ls` | repo guide | |
| L285–302 `repo status` example and labels | repo guide | header and NOTE tested |
| L304–323 `repo clone` | repo guide | URL examples tested |
| L325–346 `repo pull` eligibility, steps, never-list, hooks | repo guide "`repo pull`"; README Safety | the hook warning is in both (spec) |
| L348–367 pull report, undo, `--dry-run` | repo guide | labels and summary tested |
| L369–371 interruption | repo guide | |
| L373–380 exit status | repo guide | |
| L382–407 `rcd` | repo guide "Shell navigation (`rcd`)"; README link | the only copy, markers unchanged |
| L409–430 migration from `scripts` | repo guide "Migrating from `scripts`" (condensed) | link updated, see 9 |
| L432–477 development basics, dependencies, network | README Development (commands) + development guide | |
| L479–517 CI, macOS workflow, tool policy, platforms | development guide | |
| L519–547 audit and runbook | development guide | |
| L549–560 Dependabot, uv pin | development guide | |
| L562–564 recommended repository settings | development guide "Repository settings" | reworded to state which settings are currently off (section 11) |
| *(new)* Git ≥ 2.36, timeouts, Python 3.14 pinning for tools, upgrade/uninstall, licence, security policy | README / guides | from source and verification |

## 6. Guide outlines

Each guide is plain Markdown. It starts with `# <command>` and a one-paragraph summary, and ends with "Exit status" and "Troubleshooting". The headings below fix the anchors that the README links to.

- **`docs/repo.md`**:
  - Overview
  - Usage (global options before the subcommand)
  - Repository root (`--root`, `REPO_HOME`, `~/code`)
  - Layouts and discovery
  - `repo ls`
  - `repo status`
  - `repo clone`
  - `repo pull` (eligibility, steps, what it never does, hooks, report, undo, `--dry-run`, interruption)
  - Exit status
  - Shell navigation (`rcd`), with the bash/zsh note, the fzf requirement, "never installed automatically" and the markers
  - Migrating from `scripts`
  - Troubleshooting:
    - Android Repo collision;
    - `remote set-head`;
    - Git version;
    - dirty or diverged checkouts;
    - skipped repositories.
- **`docs/git-branch-cleanup.md`**:
  - Overview (the naming note)
  - Usage
  - Preview, refresh and apply
  - Which branches are deleted
  - Protected branches (patterns, `branch-cleanup.protect`, never written)
  - Why some merged branches are kept (squash/rebase, local-only branches, other remotes, missing upstream, linked worktrees)
  - Base branch
  - Remotes
  - Applying and confirmation
  - Recovering a branch
  - Limitations (not atomic; Git ≥ 2.36; 120 s network timeout)
  - Exit status
  - Troubleshooting
  - Every `--apply` example carries a comment saying that it deletes branches after confirmation.
- **`docs/jwt-decode.md`**:
  - Overview (inspection, signature verification, claim validation and application authorisation compared)
  - Token input (precedence: positional, then `--file`, then stdin; the shell-history risk)
  - Inspection
  - Verification
  - Options
  - Key requirements
  - JWKS retrieval
  - Security limitations
  - Errors and debugging
  - Exit status
  - Examples use `idp.example.invalid` and `$TOKEN`, never real tokens.
- **`docs/development.md`**:
  - Requirements
  - Setting up
  - Running the commands from a checkout
  - Quality checks
  - Formatting
  - Tests (default, offline; packaging; `CI`/`DEV_UTILS_REQUIRE_ZSH`)
  - Building
  - Network access
  - Continuous integration
  - Tested platforms
  - Dependency auditing
  - Dependency updates
  - Repository settings
  - Optional `direnv` (`.envrc`)
  - Troubleshooting:
    - stale lockfile;
    - zsh skips;
    - uv offline.
  - The hosted macOS workflow is described as available. It is not claimed to have passed, because it has not been dispatched [verified: no runs].

## 7. Installation verification [verified unless marked]

Tested with uv 0.14.0 and pipx 1.22.0 (through `uvx`; pipx is not installed on this machine). Everything ran in a temporary `UV_TOOL_DIR`/`UV_TOOL_BIN_DIR`/`PIPX_HOME`/`PIPX_BIN_DIR`, which was then deleted. No real installation, PATH or shell file was touched.

| Command | Result |
|---|---|
| `uv tool install --python 3.14 "git+https://github.com/codespider/dev-utils.git@main"` | Installs `git-branch-cleanup`, `jwt-decode` and `repo` from `f7d06a2`; all `--help` exit 0; the receipt pins Python 3.14 |
| …without `--python` | Uses the newest interpreter found. On a host with only an old Python, uv **downloaded 3.15**. `--python 3.14` is kept so that installs match the CI baseline |
| …with no `@main` | Same result (follows the default branch). `@main` is kept to make the tracked branch explicit |
| `uv tool upgrade dev-utils` after the branch moved, version still 0.1.0 | **Picks up the new commit** ("Reinstalled dev-utils v0.1.0"). With no new commit, it prints "Nothing to upgrade" |
| `uv tool install --reinstall` / `--force` | Also refetch, but are unnecessary; `--force` is about overwriting foreign executables [docs] |
| `uv tool uninstall dev-utils` | Removes all three executables |
| `uv tool install --python 3.14 .` (checkout) | Not editable. After `git pull`, `uv tool upgrade dev-utils` rebuilds from the directory |
| `pipx install --python python3.14 "git+…@main"` | Installs all three. Without `--python`, pipx 1.22 picked 3.15 |
| `pipx upgrade dev-utils` after the branch moved | Moves to the new commit, but prints "dev-utils is unchanged at version 0.1.0", which is misleading |
| `pipx reinstall dev-utils` | Picks up the new commit with no misleading output. **Chosen for the README** |
| `pipx install --force --python …` | pipx ignores `--python` with `--force`. Not documented |
| `pipx uninstall dev-utils` | Removes all three |
| `uv tool update-shell` / `pipx ensurepath` | Only their help was read; they edit shell files and were not run. The README mentions them as the user's own choice |

**Upgrade and uninstall strategy (revised, R3):**
- Document only `uv tool upgrade dev-utils` and `uv tool uninstall dev-utils`. `uv tool upgrade` was observed to refresh a Git install whose version did not change.
- The pipx rows above are kept as a record of what was evaluated. pipx is not documented.
- Say explicitly that the version number does not change between commits.
- The README uses `@main` without quotes, as in the owner's command. The URL contains no shell metacharacters, so quoting is unnecessary.

## 8. Documentation tests and source distribution

### Tests

- **`tests/test_repo_docs.py`:**
  - read `docs/repo.md` instead of `README.md`;
  - keep `rcd_function()`, the four bash/zsh `rcd` tests, the fzf stub, cancellation, and `test_missing_shell_policy` unchanged;
  - `organizer_section()` becomes the whole guide;
  - keep the labels and exit codes, status header and NOTE, and clone-URL parsing tests;
  - **remove** `test_existing_sections_preserved`, whose order contract is being dropped;
  - **add** a test that exactly one of `README.md`/`docs/*.md` contains `<!-- rcd:begin -->` and that it is `docs/repo.md`.
- **New `tests/test_docs.py`** (stdlib only: `re`, `tomllib`, `pathlib`; offline):
  - *command coverage*: the scripts in `[project.scripts]` match the README table rows one for one; each row's link target exists under `docs/`.
  - *link resolution*:
    - collect inline links outside fenced code in `README.md`, `docs/*.md` and `SECURITY.md`;
    - skip `http(s):`/`mailto:` links;
    - resolve each path relative to its file, and fail if it is missing or escapes the repository;
    - check `#fragments` against the target's heading anchors, computed with GitHub's rules (lower-case; drop characters other than letters, digits, spaces, `-` and `_`; spaces become `-`; `-1`, `-2` suffixes for duplicates);
    - the failure message names the source file and the link.
  - *CI badge*: exactly one `badge.svg` image before the first `## `, pointing at `codespider/dev-utils/actions/workflows/ci.yml` with `branch=main`. This adds the missing test for an existing requirement.
  - *contracts*:
    - `jwt_util.WARNING_UNVERIFIED` appears in `docs/jwt-decode.md`;
    - every exit code appears in each guide's exit-status table;
    - every name in `git_branch_cleanup.core.BUILTIN_PROTECTED` appears in its guide;
    - `REPO_HOME` and `~/code` appear in `docs/repo.md`;
    - no file contains `github.com/codespider/scripts`;
    - `uv tool install`/`pipx install` appear only in README and `docs/development.md`;
    - `SECURITY.md` is linked from the README.
  - *shell syntax*: each ```` ```bash ```` block in README and guides passes `bash -n`. The bash tool policy is `require_tool("bash", required_in_ci=True)`.
- **Rejected:** full-paragraph assertions, heading-order checks, line counts, snapshots, Markdown parsing dependencies and live link checks. External URLs are checked once by hand during implementation (task 13.4) and never in CI.

### Source distribution

- setuptools includes `README.md`, `LICENSE`, `pyproject.toml` and the packages by default [verified: the current sdist]. `docs/` and `SECURITY.md` are **not** included.
- After the change, `tests/test_repo_docs.py` and `tests/test_docs.py` read them, so without a `MANIFEST.in` change the default suite would fail from an extracted sdist. That breaks the `tool-packaging` requirement "Source distribution is usable on its own".
- The smallest change is:

  ```text
  # Documentation read by the default test suite.
  recursive-include docs *.md
  include SECURITY.md
  ```

- The wheel is unaffected: `[tool.setuptools] packages` lists only the three packages and `jwt_util`. A packaging test asserts that the wheel has no `docs/` or `SECURITY.md` and that the sdist does.
- The wheel `METADATA` long description stays `README.md`. The existing first-200-characters check still holds.

### Relative or absolute links

- Relative links (`docs/repo.md`) work on GitHub on any branch, in forks and in a local checkout or extracted sdist, and the link test can check them.
- When the long description is rendered outside GitHub (wheel metadata viewers, or PyPI if it is ever published), they break.
- Absolute `https://github.com/codespider/dev-utils/blob/main/...` links work everywhere but always point to `main`, and the link test cannot check them offline.
- **Decision:** use relative links. The project is not published, and correctness on GitHub and in the checkout matters more. If it is ever published, rewriting the README links is a small separate change. No build-time rewriting is added.

## 9. Historical `scripts` references [verified]

- `https://github.com/codespider/scripts` redirects (301) to `old-repos/scripts`, which is archived and licensed Apache-2.0.
- Commit `4c51609` ("Added setup.py", 2019-03-17) exists. It is **followed** by `5ffe246` (2026-12-24, README-only archival note), so "last commit" is no longer accurate.
- The guide will say: "the original implementation in [old-repos/scripts](https://github.com/old-repos/scripts) (historical reference: commit `4c51609`)". It will keep the statement that this is an independent MIT reimplementation and that no code was copied.
- The condensed migration notes keep:
  - the symlink removal check (`ls -l /usr/local/bin/repo`, then remove it only if it points to `scripts/main.py`);
  - replacing `alias rcd=…` with the function;
  - that `REPO_HOME` still works;
  - flat as the new default with `--layout hierarchical` for the old structure;
  - the retirement of `repo1`;
  - the update-behaviour differences, as a shortened comparison table.
- Archived OpenSpec records are not edited.

## 10. Repository housekeeping [verified]

| Class | Finding | Proposal |
|---|---|---|
| A (docs fix) | Stale `codespider/scripts` link; "last commit" wording | Fix (section 9) |
| A | Three divergent installation snippets; pipx example needs uv | Consolidate (section 7) |
| A | "Changes in this version" release notes in reference text | Remove (section 5) |
| A | Git ≥ 2.36 only mentioned in an exit table; timeouts and discovery exclusions not stated | Add to guides |
| A | "Recommended repository settings" does not say they are currently off | Reword in development guide |
| B (tracked files) | No tracked generated, temporary or obsolete files. `git ls-files` outside `src/`, `tests/` and `openspec/` lists exactly: `.envrc`, `.github/{dependabot.yml, workflows/ci.yml, audit.yml, macos.yml}`, `.gitignore`, `LICENSE`, `MANIFEST.in`, `README.md`, `pyproject.toml`, `uv.lock`, all in use | **Nothing to remove** |
| B | `.envrc` (`layout uv`) is tracked and used by direnv | Keep; mention it as optional in the development guide |
| C (local only) | `dist/`, `src/dev_utils.egg-info/`, caches and `__pycache__/` exist locally and are all ignored | No action; the owner may delete them locally at any time |
| C | `.DS_Store` is ignored only by the owner's global ignore file. `.claude/settings.local.json` is ignored globally and `.claude/scheduled_tasks.lock` by `.git/info/exclude`. `.ruff_cache` ignores itself | Optional: add `.DS_Store` and `.claude/` to `.gitignore` so other clones are protected (owner decision O6) |
| D (needs approval) | `.gitignore` is the generic GitHub Python template (Django, Flask, Scrapy, Celery…). It is noisy but harmless, and `*.spec` and `docs/_build/` do not affect this repository | **Leave as is** [recommendation]: trimming has no functional benefit and could hide a future need |
| D | Eight merged branches (section 11) | Owner decision O7; not part of Phase 5 completion |

## 11. Branch assessment [verified, read-only]

The repository uses squash merges, so the check compared each branch tip with its PR head and with the tree of its squash commit on `main`. `git diff <squash> <tip>` was empty for every merged branch. No branch has commits after its PR head. Nothing was deleted or pruned.

| Branch | Where | Last commit | Upstream | PR | Merge status | Unique work | Recommended action |
|---|---|---|---|---|---|---|---|
| `main` | local + origin | f7d06a2 2026-12-24 | in sync | — | default | — | Keep |
| `chore/improve-readme-and-cleanup` | local | f7d06a2 2026-12-24 | none yet | — | = main | uncommitted Phase 4 archive + Phase 5 proposal | Keep (active) |
| `ci/quality-gates` | local + origin | ee7c2de 2026-12-24 | in sync | #10 | merged → f7d06a2 | none (tree = squash) | Delete after approval |
| `feat/jwt-hardening` | local + origin | 90cfaf9 2026-12-24 | in sync | #9 | merged → 485d430 | none | Delete after approval |
| `chore/modernise-tooling` | local + origin | c04b047 2026-12-24 | in sync | #8 | merged → 08a4db5 | none | Delete after approval |
| `feat/repository-organizer` | local + origin | c2f7a94 2026-12-24 | in sync | #7 | merged → 27899fd | none | Delete after approval |
| `feat/git-branch-cleanup` | local + origin | db68e80 2026-12-24 | in sync | #6 | merged → 687c605 | none | Delete after approval |
| `fix-setup-for-pipx` | local | e53aadb 2025-11-25 | gone | #5 | merged → ce2b4c4 | none (patch-equivalent) | Delete local after approval |
| `jwt_parser_tool` | local | 5177158 2025-11-25 | gone | #4 | merged → 9bace42 | none | Delete local after approval |
| `migrate-to-uv` | local | 5e79845 2025-11-25 | gone | #3 | merged → 7c6b5b3 | none | Delete local after approval |
| `dependabot/uv/python-dependencies-13bb5f5878` | origin | 7be76d8 2026-12-24 | — | #11 open | open | click 8.5.1 | Keep (Dependabot-managed) |
| `dependabot/uv/setuptools-gte-84.2.1` | origin | aae7c18 2026-12-24 | — | #12 open | open | setuptools floor | Keep (Dependabot-managed) |

`git-branch-cleanup` itself would keep all of these, because squash merges are not ancestors of `main`. This is the documented, intended behaviour and a useful real example for the guide's "Why some merged branches are kept" section. If approved, the owner deletes the branches manually: `git branch -D` for local branches, because the squash means `-d` refuses them, and `git push origin --delete` for remote branches.

## 12. GitHub metadata and settings

**Current state** [verified, GET only; no permission errors]:

| Item | State |
|---|---|
| Description | "Developer Utility scripts and tools" |
| Website, topics | none |
| Licence detected | MIT |
| Dependency graph | enabled (SBOM endpoint 200) |
| Dependabot version updates | active (PRs #11, #12) |
| Dependabot alerts | **disabled** (404 "Vulnerability alerts are disabled") |
| Dependabot security updates | **disabled** |
| Private vulnerability reporting | **disabled** (`{"enabled": false}`) |
| Secret scanning / push protection | disabled |
| Code scanning | not configured |
| Branch protection / rulesets on `main` | none; therefore no required checks |
| Delete head branches on merge | disabled |
| Merge methods | squash and rebase allowed, merge commits off |

**Recommendations** [owner action; nothing is changed by Phase 5]:
- **Description:** "Command-line tools for managing Git repositories, safely cleaning up merged branches, and inspecting and verifying JWTs." This keeps the suggested wording but says "tools", to match the README.
- **Topics (7):** `python`, `cli`, `command-line`, `developer-tools`, `git`, `jwt`, `jwks`.
  - `git-tools` is dropped (redundant with `git`).
  - `developer-productivity` is dropped (marketing tone).
  - `automation` is dropped (misleading: the tools are interactive and deliberately do not automate destructive steps).
- **Website:** leave empty.
- **Settings:**
  - enable Dependabot alerts and security updates (the Dependabot configuration and documentation already assume them);
  - enable private vulnerability reporting (needed for SECURITY.md option S1);
  - optionally enable secret scanning and push protection (free for public repositories);
  - add a ruleset or branch protection for `main` that requires `CI result`;
  - enable "Automatically delete head branches".

## 13. Security policy recommendation (deferred, R7)

A short `SECURITY.md` (about 30 lines) is appropriate, because the tools handle bearer tokens, JWKS fetching, branch deletion and cloning. Proposed content:

- **Supported versions:** the latest commit on `main`; there are no release branches or backports.
- **Reporting:** the private channel chosen in O3. Public issues are not to be used for vulnerabilities.
- **Useful information:**
  - the command and options;
  - the dev-utils commit, if known (for a checkout, `git rev-parse HEAD`), Python version, Git version and operating system;
  - minimal reproduction steps using synthetic tokens, keys and repositories;
  - the expected and observed behaviour.
- **Never include:**
  - real tokens, private keys, credentials or JWKS URLs of private systems;
  - confidential repository names or content;
  - `JWT_DECODE_DEBUG` output, unless it has been redacted.
- **Expectations:**
  - reports are handled on a best-effort basis by the single maintainer, with no response-time commitment;
  - please allow time for a fix before public disclosure;
  - scope: the three commands and this repository's workflows.

**Channel options** (O3). Private vulnerability reporting is currently disabled [verified]:
- **S1 (recommended):** the owner enables GitHub private vulnerability reporting. SECURITY.md links to `https://github.com/codespider/dev-utils/security/advisories/new`. No email address is published.
- **S2:** a dedicated contact address that the owner provides. No address is invented or taken from Git metadata.
- **S3:** no SECURITY.md until a channel exists. The `project-documentation` "Security policy" requirement and its tasks would then be dropped from this change.

## 14. Owner decisions (resolved)

| ID | Decision | Outcome |
|---|---|---|
| O1 | Personal paragraph | Replaced by the owner's revised introduction (R2) |
| O2 | Maintenance statement | Not added (R2) |
| O3 | SECURITY.md channel | Deferred: private vulnerability reporting is disabled (R7) |
| O4 | `docs/development.md` | Adopted (R5) |
| O5 | Remove "Changes in this version" | Removed; current behaviour kept in the guide (R6) |
| O6 | `.gitignore` additions | `.DS_Store` and `.claude/` (R8) |
| O7 | Branch deletions | Reported only (R9) |
| O8 | GitHub metadata and settings | Reported only (R9) |
| O9 | Example domain | `idp.example.invalid` in the guide; no README verification example (R10) |

## 15. Alternatives considered

- **Keep a single README and only reorganise it.** Rejected: even after removing duplicates the README stays over 400 lines, and the landing page goals cannot be met.
- **MkDocs, Sphinx or GitHub Pages.** Excluded by scope. They would add dependencies, a build and hosting for four pages.
- **Keep the README section order and only add a table.** Rejected: the order reflects when each command was built, and the owner asked for order by usefulness.
- **Move `rcd` into a shipped shell file** (for example `share/rcd.sh`). Rejected: it would change the packaging, and the spec says integration is copy-paste and opt-in. The tested copy moves to the guide unchanged.
- **Absolute documentation links.** Rejected (section 8).
- **A `CHANGELOG.md` for the removed release notes.** Rejected: there are no releases and the version does not change. The history lives in Git, PRs and archived OpenSpec changes.

## 16. Risks / Trade-offs

- [External links to README anchors such as `#git-branch-cleanup-cli` break] → The README is the only entry point and the guides are linked from its first table. Search engines re-index. Accepted.
- [The guides drift from the behaviour] → Contract tests cover labels, exit codes, the warning text, protected names, the status header, clone URLs, `rcd` and links. The rest relies on review. Each guide is small enough to review with its command.
- [The sdist misses a documentation file and the default tests fail from it] → `MANIFEST.in` uses a `docs/*.md` pattern and a packaging test asserts it. The manual extracted-sdist run (task 13.3) confirms it.
- [The upgrade instructions depend on uv and pipx behaviour that changes] → The tested versions are recorded in the development guide. The instructions use plain upgrade and reinstall commands, not flags whose meaning has shifted.
- [Removing `test_existing_sections_preserved` loses a guard that documentation still exists] → It is replaced by the command-coverage, link and per-guide contract tests, which are stronger.
- [Relative links break outside GitHub] → Accepted for an unpublished project (section 8).
- [No security policy yet] → Deferred until private vulnerability reporting is enabled; recorded as a manual follow-up.

## 17. Migration Plan

1. Commit the Phase 4 archive on its own (`chore(openspec): archive add-ci-quality-gates change`). Then commit the proposal.
2. Implement in task order. Each group lands its own tests.
3. Open a PR. The hosted `CI` and a GitHub rendering review (light and dark modes, a narrow window) complete the change.
4. **Rollback:** revert the PR. No data, configuration or behaviour depends on the new files.
