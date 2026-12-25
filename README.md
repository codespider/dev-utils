# Dev Utils

[![CI](https://github.com/codespider/dev-utils/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/codespider/dev-utils/actions/workflows/ci.yml?query=branch%3Amain)

A collection of command-line tools I built to simplify everyday
development tasks — managing Git repositories, cleaning up merged
branches and inspecting JSON Web Tokens.

Each tool solves a problem I've encountered in my own workflow,
with an emphasis on predictable behaviour and safe defaults.

## Tools

| Command | What it is for | Guide |
|---|---|---|
| `repo` | List, inspect and clone the Git checkouts under one directory, and fast-forward the ones that can be updated safely | [docs/repo.md](docs/repo.md) |
| `git-branch-cleanup` | Preview and safely remove local branches whose upstream is gone and whose commits are already merged | [docs/git-branch-cleanup.md](docs/git-branch-cleanup.md) |
| `jwt-decode` | Read the header and claims of a JSON Web Token, and optionally verify its signature and claims against a JWKS | [docs/jwt-decode.md](docs/jwt-decode.md) |

`repo settings` also audits and applies GitHub repository settings across many
repositories. The [packaged policy](src/repo_organizer/settings/default.toml)
includes merge settings, protection and security. Run `repo settings plan`
with the intended targets before applying. Use `--baseline-only` for the
previous cleanup-only behaviour. See [docs/repo-settings.md](docs/repo-settings.md).

## Installation

You need:

- Python 3.14 or newer
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Git 2.36 or newer, for `repo` and `git-branch-cleanup`

Install the latest version from `main`:

```bash
uv tool install --python 3.14 git+https://github.com/codespider/dev-utils.git@main
```

This installs the `dev-utils` package into its own isolated environment and
makes all three commands available: `repo`, `git-branch-cleanup` and
`jwt-decode`. `--python 3.14` keeps the tools on the Python version that CI
tests; without it, uv may pick or download a newer interpreter.

If your shell cannot find the commands afterwards, `uv tool dir --bin` shows
where uv put them. `uv tool update-shell` adds that directory to your `PATH`
by editing your shell configuration file; run it only if you want that.

Update to the latest commit on `main` (the version number does not change
between commits, but this still fetches and installs the new commit):

```bash
uv tool upgrade dev-utils
```

Uninstall:

```bash
uv tool uninstall dev-utils
```

`repo` has the same name as Google's Android Repo tool. If both are
installed, whichever comes first on your `PATH` wins; see
[Command-name conflict with Android Repo](docs/repo.md#command-name-conflict-with-android-repo).

## Quick Start

These examples only read; none of them changes a repository, deletes a
branch or contacts a remote.

**Repositories.** `repo` works on the Git checkouts under `~/code`, or under
`$REPO_HOME` if set, or `--root DIR`.

```bash
repo ls               # one absolute path per checkout, sorted
repo status           # branch, working-tree state and tracking, offline
repo pull --dry-run   # which checkouts are eligible for a fast-forward
```

`repo pull --dry-run` runs only local checks and does not fetch, so it cannot
tell whether new commits are waiting upstream.

**Branch cleanup.** Inside a Git working tree:

```bash
git-branch-cleanup             # preview cleanup candidates
git-branch-cleanup --dry-run   # the same preview, stated explicitly
```

The preview uses your local remote-tracking refs and does not contact the
remote, so candidates are marked as not yet verified against it.

**JWT inspection.** Read the token from a file or standard input, so it does
not end up in your shell history:

```bash
jwt-decode --file token.jwt
jwt-decode < token.jwt
pbpaste | jwt-decode          # macOS clipboard
```

Inspection does **not** verify the signature, and every inspection prints a
warning saying so. Verification against a JWKS is covered in the guide.

## Documentation

- [Repository organizer (`repo`)](docs/repo.md): discovery, layouts, `clone`,
  `pull`, shell navigation with `rcd`, and migrating from the original
  `scripts` repository.
- [Git branch cleanup](docs/git-branch-cleanup.md): eligibility rules,
  protected branches, `--refresh` and `--apply`, and recovering a branch.
- [JWT decoder](docs/jwt-decode.md): inspection, verification, JWKS
  requirements and limits, and error handling.
- [Development](docs/development.md): setting up a checkout, quality checks,
  tests, packaging, CI and dependency maintenance.

## Development

Contributions start from a checkout with `uv sync --locked`. The
[development guide](docs/development.md) has the full workflow, including
running the commands from the checkout, the quality checks and the test suites.

## License

dev-utils is released under the [MIT licence](LICENSE).
