# Development

[← Back to the README](../README.md)

This guide covers working on dev-utils itself: setting up a checkout, running
the quality checks and tests, building, and how CI and dependency maintenance
work.

## Requirements

- Python 3.14 or newer
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Git 2.36 or newer
- bash (and zsh, if you want the zsh shell tests to run rather than skip)

`pyproject.toml` and `uv.lock` are the only dependency definitions.

- **Runtime dependencies** (installed with the package): `click` and
  `pyjwt[crypto]`.
- **Development dependencies** (the `dev` group, installed by `uv sync` and
  never shipped with the package): pytest, Ruff and mypy.

## Setting up

```bash
git clone https://github.com/codespider/dev-utils.git
cd dev-utils
uv sync --locked
```

With [just](https://just.systems/), `just` lists the same commands under standard names:
`just sync`, `just check` (lint, format check, types, default tests), `just test-packaging`,
`just build` and `just ci-checks` (all of the above plus the lock check, as CI runs them).

If you use [direnv](https://direnv.net/), the tracked `.envrc` (`layout uv`)
activates the project environment when you enter the directory. It is
optional.

## Running the commands from a checkout

Inside the checkout, `uv run` runs the commands from the project environment
without installing them:

```bash
uv run repo --help
uv run git-branch-cleanup --help
uv run jwt-decode --help
```

To install the commands from a checkout instead of from GitHub:

```bash
uv tool install --python 3.14 .
```

This is a regular, non-editable install. After `git pull`, run
`uv tool upgrade dev-utils` to rebuild it from the directory.

## Quality checks

These run **offline** once the environment is synced:

```bash
uv lock --check
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run pytest -q
```

To apply formatting locally:

```bash
uv run ruff format .
```

## Tests

The default suite (`uv run pytest -q`) uses only temporary directories, local
Git repositories, a stub fzf and simulated JWKS responses. It never reads or
changes your Git configuration, your repositories or your installed tools.
Add `-rs` to see the reason for every skipped test.

Packaging tests are opt-in, because they build the package and install it
into temporary virtual environments:

```bash
uv run pytest -m packaging   # build, inspect and install the wheel and sdist
```

Tests that need an external tool are always collected. If the tool is
missing, they are skipped with a reason. When the `CI` environment variable
is set (to anything other than empty, `false` or `0`), a missing required
tool fails instead: `uv` and `bash` everywhere, and `zsh` on macOS. Setting
`DEV_UTILS_REQUIRE_ZSH=true` makes a missing `zsh` fail on any platform; the
Python 3.14 CI job sets it.

The documentation tests check the README and these guides: links and
anchors, the commands and options shown in examples, exit-status tables,
key warnings, and that the `rcd` function in
[docs/repo.md](repo.md#shell-navigation-rcd) works under bash and zsh.

## Building

```bash
uv build   # write the sdist and wheel to dist/
```

The source distribution contains the complete test suite, `uv.lock` and the
documentation, so `uv sync --locked` and `uv run pytest` work from an
extracted sdist.

## Network access

`uv sync --locked`, `uv lock`, `uv build` and `uv run pytest -m packaging`
may need to download dependencies, unless uv's cache already has them. The
packaging tests resolve `click` and `pyjwt[crypto]` from the package index
using the declared constraints. `uv audit` always needs network access. The
quality checks and the default tests above do not.

## Continuous integration

The [CI workflow](../.github/workflows/ci.yml) runs on every pull request to
`main`, every push to `main` and on manual dispatch:

- **Quality:** `uv lock --check`, `uv sync --locked`, Ruff lint, Ruff format
  check and mypy.
- **Tests:** `uv run pytest -q -rs` with uv offline, on Ubuntu 24.04 (x86_64)
  with Python 3.14 and 3.15. The Python 3.14 job also installs zsh, so the
  `rcd` shell function runs under both bash and zsh.
- **Packaging:** `uv run pytest -m packaging -rs` and `uv build`.
- **CI result:** passes only when all of the above passed.

macOS is not part of required CI, because hosted macOS arm64 runners can wait
a long time for capacity. The
[macOS compatibility workflow](../.github/workflows/macos.yml) runs the same
test suite on macOS 26 (arm64) with Python 3.14. It runs only when started by
hand from the Actions tab, and its result does not affect `CI result`.

uv is pinned in the workflows together with the SHA-256 checksums of its
release archives. Update the version and checksums together, in all three
workflow files.

### Tested platforms

- Linux: Ubuntu 24.04 (x86_64) with Python 3.14 and 3.15, on every pull
  request and push to `main`.
- macOS: Apple Silicon with Python 3.14, verified locally. The manual macOS
  compatibility workflow can repeat this on a hosted runner.
- Windows is not tested.

The installation commands in the README were checked with uv 0.14.0.

## Dependency auditing

```bash
uv audit --locked --preview-features audit-command   # needs network access
```

The audit checks every locked package, including runtime, development and
platform-specific dependencies, against the [OSV](https://osv.dev) advisory
database. Only package names and versions are sent. The
[Dependency audit workflow](../.github/workflows/audit.yml) runs it for pull
requests that change `pyproject.toml` or `uv.lock`, on pushes to `main`,
weekly (Mondays 09:00 IST) and on demand. It is reported separately from
`CI result`.

If the audit fails:

1. If it reports **known vulnerabilities**, see which dependency pulls the
   package in with `uv tree --invert --package NAME`.
2. Update just that package with `uv lock --upgrade-package NAME`, run the
   checks above and open a pull request.
3. If it reports that it **could not complete**, the advisory service or
   network failed. Re-run the job; this is not a finding.

Advisories are never ignored by default. If one must be, list its single ID
under `[tool.uv.audit] ignore` in `pyproject.toml` with a comment explaining
why.

GitHub disables scheduled workflows after 60 days without repository
activity; re-enable the audit from the Actions tab if that happens.

## Dependency updates

Dependabot proposes updates weekly (Mondays 09:00 IST), for the Python
dependencies in `pyproject.toml` and `uv.lock` and for the GitHub Actions used
by the workflows. Minor and patch updates are grouped per ecosystem, major
updates arrive as separate pull requests, and routine updates wait 7 days
after release. Security updates are not delayed. Update pull requests run the
same CI checks and are never merged automatically.

## Repository settings

These GitHub settings are recommended. They are managed by hand in the
repository settings and are not configured by any file here:

- Dependabot alerts and Dependabot security updates;
- private vulnerability reporting;
- branch protection or a ruleset for `main` that requires `CI result`;
- automatic deletion of merged head branches.

## Specifications

Behaviour is specified with [OpenSpec](https://github.com/Fission-AI/OpenSpec)
under `openspec/`. `openspec/specs/` holds the current requirements for each
capability, `openspec/changes/` holds proposed changes, and
`openspec/changes/archive/` holds completed ones. Validate them with:

```bash
openspec validate --all --strict
```

## Troubleshooting

### `uv lock --check` fails

`pyproject.toml` and `uv.lock` disagree. Run `uv lock` (without `--upgrade`)
and commit the updated lockfile with the change that caused it.

### zsh tests are skipped

zsh is not installed. Install it to run them, or set
`DEV_UTILS_REQUIRE_ZSH=true` to make their absence fail instead of skip.

### Packaging tests fail offline

They need the package index or a populated uv cache. Run them once with
network access.
