# Proposal: Improve the README and tidy the repository

## Why

`README.md` is now 565 lines and is the only documentation file. It grew phase by phase: each command section was appended in the order it was built, and each brought its own installation instructions and its own historical notes. A reader who finds the repository on GitHub cannot tell within the first screen what dev-utils is, which commands it provides, how to install it once, or how to try each command safely. The current description is "Developer Utility scripts and tools". The first section is the most specialised command (`jwt-decode`). There are three different installation instructions in three places, and the Development section has grown to about 130 lines of CI and maintenance detail.

This is the last planned modernisation phase. Before the project goes into normal maintenance, its documentation should be easy to scan, accurate against the current behaviour, and organised so that later changes touch one small file rather than one large one.

### Problems observed in the current documentation (at `f7d06a2`)

- **No overview.** There is no list of commands, no single installation section and no quick start. A one-line generic description sits above a 140-line `jwt-decode` reference.
- **Installation duplicated three ways.** The `jwt-decode` section has `pipx install --python "$(uv python find 3.14)" git+…`, which makes pipx depend on uv. The `git-branch-cleanup` section has `uv tool install .` / `pipx install .`. The `repo` section has `uv tool install --force .`. None of them explains upgrading or uninstalling, and none says that a Git-based install keeps the version at `0.1.0` across commits.
- **Release history mixed into the reference.** The "Changes in this version" list in the `jwt-decode` section is a changelog for Phase 3.5, not usage documentation.
- **Stale link.** The migration note links to `https://github.com/codespider/scripts`. That repository has been transferred to `old-repos/scripts` and archived. It also calls `4c51609` the "last commit", which may no longer be true.
- **Reference depth in the landing page.** JWKS network limits, branch-cleanup eligibility rules, the `repo pull` algorithm, the migration comparison table and the CI architecture are all at the top level of the README.
- **Undocumented details.** The Git minimum version (2.36) appears only in an exit-status table. The README does not state the network timeouts used by `repo pull`/`repo clone` and `git-branch-cleanup --refresh`. It says nowhere that a single installation provides all three commands, until halfway through the file.
- **Structure locked in by tests and specs.** `tests/test_repo_docs.py` asserts the section order `jwt-decode` → `git-branch-cleanup` → `repo`. It extracts the `rcd` function and checks pull labels by splitting `README.md` on `## Repository organizer`. The `developer-tooling` spec requires the same section order and a Development section "at its end" that contains all of the CI detail. The `repository-organizer` spec requires `rcd` and the hook warning to live in the README.
- **No security policy.** The tools handle bearer tokens, JWKS endpoints, branch deletion and cloning, but the repository does not say how to report a vulnerability privately.

## What Changes

- **README becomes a landing page** (target about 120–180 lines, an editorial target that is not tested). Structure, revised after owner review:
  - `# Dev Utils`, the existing CI badge (the only badge), and the owner's introduction text, used verbatim;
  - **Tools**: a table in the order `repo`, `git-branch-cleanup`, `jwt-decode`, describing the problem each command solves and linking to its guide;
  - **Installation**: **uv only**. Requirements, the Git install command, upgrade and uninstall, all verified in isolated environments. A PATH note says that `uv tool update-shell` edits shell configuration. The Android Repo name-conflict warning is kept. Checkout and development installs move to `docs/development.md`;
  - **Quick Start**: read-only, offline examples for all three commands. Cloning, pulling, refreshing, deleting and network verification are documented only in the guides;
  - **Documentation**: links to the four guides;
  - **Development**: a short pointer to `docs/development.md`;
  - **License**: one line linking to `LICENSE`.
- **pipx is removed** from all current user-facing documentation. No other installer is introduced. Archived OpenSpec records are not edited.
- **New `docs/` directory** of plain Markdown guides:
  - `docs/repo.md`, `docs/git-branch-cleanup.md` and `docs/jwt-decode.md` contain the detailed behaviour, limitations, exit codes and troubleshooting moved from the README. The only copy of the `rcd` function, inside its existing `<!-- rcd:begin -->`/`<!-- rcd:end -->` markers, moves to `docs/repo.md`;
  - `docs/development.md` contains the CI, platform, audit, Dependabot and maintenance detail.
  - No documentation generator, site or build step.
- **Content is preserved or accounted for.** Every block of the current README is mapped in design.md to its new location. Only two items are removed: the Phase 3.5 "Changes in this version" list, which is release history and is recorded in the archived OpenSpec change and PR #9, and the redundant per-section install snippets.
- **Historical references.** Links point to the archived `old-repos/scripts`. `4c51609` is described as the historical implementation reference. The migration notes are condensed in `docs/repo.md`, and the README carries no migration history.
- **`SECURITY.md` is deferred.** GitHub private vulnerability reporting is disabled (verified read-only), and the owner chose not to publish a non-functional link or an email address. The setting to enable is recorded in design.md. The policy can be added once it is on.
- **`.gitignore`**: add `.DS_Store` and `.claude/` (owner-approved), after checking the existing patterns.
- **Documentation tests are rewritten around contracts instead of layout:**
  - `rcd` is extracted from `docs/repo.md` and run under real bash and zsh with the fzf stub, as today;
  - the status header, pull labels, exit codes and clone URL examples are checked against the source in the guide;
  - every installed console script appears in the README command table and links to an existing guide;
  - every relative link and `#anchor` in `README.md` and `docs/*.md` resolves;
  - documented commands and long options exist in the CLI definitions, `bash` blocks pass `bash -n`, pipx is not advertised, the install commands use the declared distribution name and the canonical URL, and the key safety warnings are present;
  - the CI badge requirement is kept;
  - the section-order test is removed.
  - Standard library only, offline, no snapshots, no line counts.
- **Packaging:** `MANIFEST.in` gains `recursive-include docs *.md`, so the extracted sdist still contains everything the default tests read. A packaging test asserts this. The wheel is unchanged, and its long description is still `README.md`.
- **Evidenced housekeeping only.** design.md classifies each finding. Items that delete or change working configuration, branches or GitHub settings are listed for owner approval and are not part of the implementation unless approved.
- **Phase 4 archival** (already done in this branch, separately from the proposal): `add-ci-quality-gates` is archived, and its deltas are synced into the main specs.

No application behaviour, command name, option, dependency, Python baseline, CI workflow behaviour or version changes. The one workflow edit, approved by the owner, updates the README reference in the dependency audit's error message.

## Capabilities

### New Capabilities

- `project-documentation`: the documentation set as a product surface. It covers the README as landing page (purpose, command discovery, uv installation, safe quick start), dedicated per-command and development guides, preserved safety warnings, and resolvable internal links. These are documentation contracts that are checked offline.

### Modified Capabilities

- `developer-tooling`: "Documented development workflow" changes from a README Development section at the very end, containing all detail and preserving the old command section order, to a concise README Development section plus `docs/development.md`. The obsolete `jwt-decode` → `git-branch-cleanup` → `repo` order scenario is replaced. "Documented continuous integration" keeps the single README badge and moves platform, audit and Dependabot detail to `docs/development.md`.
- `repository-organizer`: "Repository hooks are preserved" and "Documented shell navigation" refer to the repository organizer guide instead of the README, and the guide holds the single tested copy of `rcd`.
- `tool-packaging`: "Source distribution contents" adds the documentation files read by the default test suite (`docs/*.md`), plus `SECURITY.md` once it exists.

## Impact

- **Files added:** `docs/repo.md`, `docs/git-branch-cleanup.md`, `docs/jwt-decode.md`, `docs/development.md`. (`SECURITY.md` is deferred.)
- **Files modified:** `README.md`, `MANIFEST.in`, `.gitignore`, `tests/test_repo_docs.py`, `tests/test_packaging.py`, and a new offline test module for documentation links and command discovery (`tests/test_docs.py`).
- **Workflow message only:** `.github/workflows/audit.yml`, where the error annotation now points to `docs/development.md#dependency-auditing`.
- **Unchanged:** `src/`, `pyproject.toml`, `uv.lock`, the other workflow files and Dependabot configuration, `.envrc`, `LICENSE`, the Python baseline and all runtime and development dependencies.
- **Users:** one uv installation section, with commands for upgrading and uninstalling that actually refresh a Git install. Existing installs keep working, and command names and behaviour are unchanged. Bookmarks to README anchors such as `#repository-organizer-repo-cli` will land on the README top instead of the section. The guides are one click away from the command table.
- **Contributors:** documentation changes are local to one guide. Tests check documentation contracts rather than headings and order.
- **Packaging:** the sdist grows by the four guides. The wheel's file list, entry points and metadata are unchanged, apart from the README text embedded as the long description.
