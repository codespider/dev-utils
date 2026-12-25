# project-documentation Specification

## Purpose

Defines the dev-utils documentation set as a product surface. The README works as the landing page, installation guide and quick-start reference. Dedicated Markdown guides cover each command and development, and all internal links resolve. The documentation stays accurate, discoverable and checkable offline.

## Requirements

### Requirement: README landing page structure
`README.md` SHALL start with a level-1 title, the CI badge and a short introduction. These level-2 sections SHALL follow: Tools, Installation, Quick Start, Documentation, Development and License. The README SHALL contain no other badge and no images.

#### Scenario: Required sections
- **WHEN** the level-2 headings of `README.md` are read
- **THEN** they include `Tools`, `Installation`, `Quick Start`, `Documentation`, `Development` and `License`

### Requirement: Every installed command is discoverable
The README Tools table SHALL list every console script the distribution declares. Each row SHALL give the executable name in inline code, a one-line description of the problem the command solves, and a link to that command's guide under `docs/`.

#### Scenario: Table matches the declared scripts
- **GIVEN** the console scripts declared in `pyproject.toml`
- **WHEN** the README Tools table is read
- **THEN** it has exactly one row per declared script, and each row links to an existing guide under `docs/`

### Requirement: uv is the documented installation method
The README Installation section SHALL be the only place that tells users how to install the tools. It SHALL:
- state that Python 3.14 or newer and uv are required, and Git where needed;
- link to uv's installation documentation;
- state that one installation provides all commands in an isolated environment;
- install from the canonical repository URL `https://github.com/codespider/dev-utils.git`.

#### Scenario: Canonical install command
- **WHEN** the Installation section is read
- **THEN** it contains `uv tool install` with `git+https://github.com/codespider/dev-utils.git@main`, and `uv tool upgrade` and `uv tool uninstall` with the distribution name declared in `pyproject.toml`

#### Scenario: No other installers are advertised
- **WHEN** `README.md` and `docs/*.md` are searched
- **THEN** they contain no `pipx`, no `pip install` of dev-utils, no PyPI instruction and no `sudo`

#### Scenario: Checkout installation lives in the development guide
- **WHEN** `README.md` and `docs/*.md` are searched for `uv tool install`
- **THEN** it appears only in the README Installation section and in `docs/development.md`

### Requirement: Upgrade and uninstall commands are verified
The Installation section SHALL document how to update to the latest commit of `main` and how to uninstall. Each command SHALL be checked in an isolated tool environment before it is documented. The update command SHALL replace a Git installation even when the package version has not changed.

#### Scenario: Refresh with an unchanged version
- **GIVEN** an isolated uv tool environment with dev-utils installed from an earlier commit of a branch
- **WHEN** the documented update command runs after the branch has advanced without a version change
- **THEN** the installed commands come from the newer commit

#### Scenario: Uninstall removes all commands
- **WHEN** the documented uninstall command runs in an isolated tool environment
- **THEN** none of `repo`, `git-branch-cleanup` and `jwt-decode` remain in that environment's executable directory

### Requirement: Safe quick start
The README Quick Start SHALL cover all three commands using only operations that change no repository, branch, file or remote and contact no remote server. Commands that clone, pull, refresh, delete or verify over the network SHALL be documented only in the guides. The JWT example SHALL read the token from standard input or a file, contain no real token, and state that inspection does not verify the signature.

#### Scenario: Quick Start examples are non-destructive and offline
- **WHEN** every command in the Quick Start code blocks is listed
- **THEN** none of them is `repo pull` without `--dry-run`, `repo clone`, `git-branch-cleanup --refresh`, `git-branch-cleanup --apply` or `jwt-decode --verify`

#### Scenario: Unverified inspection is stated
- **WHEN** the JWT part of the Quick Start is read
- **THEN** it says that the signature is not verified

### Requirement: Documented commands and flags exist
Every invocation of `repo`, `git-branch-cleanup` or `jwt-decode` in a `bash` code block of the README or the guides SHALL use only subcommands and long options that the installed command defines.

#### Scenario: Invented option
- **GIVEN** a guide containing `repo pull --force`
- **WHEN** the default test suite runs
- **THEN** a documentation test fails naming the command and the unknown option

### Requirement: Dedicated guides
Detailed documentation SHALL live in `docs/repo.md`, `docs/git-branch-cleanup.md`, `docs/jwt-decode.md` and `docs/development.md`, as plain Markdown with no generator or build step. Each guide SHALL have a title, explain when to use the tool, give examples, and link back to `README.md`. Each command guide SHALL document that command's exit statuses. The README Documentation section SHALL link to all four guides.

#### Scenario: Guide exit statuses
- **WHEN** each command guide is read
- **THEN** it has an exit-status table whose codes match the command's specification (`0`, `1`, `2` and `130` for `repo` and `git-branch-cleanup`; `0`, `1` and `2` for `jwt-decode`)

#### Scenario: Guides link back
- **WHEN** each file under `docs/` is read
- **THEN** it contains a relative link to `../README.md`

#### Scenario: No documentation build
- **WHEN** the repository is inspected
- **THEN** there is no documentation generator configuration, documentation dependency or documentation build workflow

### Requirement: Safety warnings are preserved
The guides SHALL keep the established safety warnings:
- `docs/jwt-decode.md`: the exact unverified-claims warning line, that inspection establishes nothing, that verification is not application authorisation, the risk of passing tokens as arguments, and the `JWT_DECODE_DEBUG` sensitive-data warning;
- `docs/repo.md`: that `repo pull` runs repository hooks;
- `docs/git-branch-cleanup.md`: that deletion uses `git branch -d` after confirmation.

#### Scenario: JWT warning text
- **WHEN** `docs/jwt-decode.md` is read
- **THEN** it contains the exact line that inspection prints on standard error, and warnings about argument tokens and debug output

#### Scenario: Squash merges are not over-claimed
- **WHEN** `docs/git-branch-cleanup.md` explains squash-merged and rebased branches
- **THEN** it says they are kept when Git cannot establish ancestry, not that they are always kept

### Requirement: Internal links resolve
Every relative link in `README.md` and `docs/*.md` SHALL point to an existing file in the repository. Every `#fragment` in such a link, or in an in-page link, SHALL match a heading anchor in the target file, according to GitHub's anchor rules.

#### Scenario: Broken file link
- **GIVEN** a documentation file that links to `docs/missing.md`
- **WHEN** the default test suite runs
- **THEN** a test fails naming the source file and the broken link

#### Scenario: Broken anchor
- **GIVEN** a link to `docs/repo.md#no-such-heading`
- **WHEN** the default test suite runs
- **THEN** a test fails naming the missing anchor

### Requirement: Documentation checks are offline and contract-based
Documentation tests SHALL run offline in the default test suite using the standard library and the project's existing dependencies, without contacting external URLs. They SHALL check documented contracts (files, links, command coverage, options, labels, exit codes, warnings, shell syntax, the shell function), not exact prose, heading order or line counts.

#### Scenario: Prose edits do not break tests
- **WHEN** a paragraph is reworded without changing any link, command, option, label, exit code or warning line
- **THEN** the documentation tests still pass

#### Scenario: Shell examples are syntactically valid
- **WHEN** each `bash` code block in the README and guides is checked with `bash -n`
- **THEN** every block passes

### Requirement: Current repository references
Active documentation SHALL link to the predecessor repository at its archived location `https://github.com/old-repos/scripts`, not `codespider/scripts`. It SHALL describe commit `4c51609` as the historical implementation reference, not as that repository's last commit, and SHALL NOT imply that the predecessor's licence applies to dev-utils.

#### Scenario: Stale predecessor link
- **WHEN** `README.md` and `docs/*.md` are searched
- **THEN** none contains `github.com/codespider/scripts`

### Requirement: Licence reference
`README.md` SHALL state that dev-utils is released under the MIT licence and link to `LICENSE`, without reproducing the licence text.

#### Scenario: Licence link
- **WHEN** `README.md` is read
- **THEN** it contains a link to `LICENSE` and names the MIT licence
