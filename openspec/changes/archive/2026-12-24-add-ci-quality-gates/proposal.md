# Proposal: Add CI quality gates

## Why

Every quality gate in dev-utils (lockfile, Ruff, mypy, the default and packaging test suites, building) is enforced only when a developer remembers to run it locally on one machine. Nothing verifies pull requests automatically. Nothing proves that Linux or newer Python releases work. Nothing notices newly published advisories against the locked dependencies, and nothing proposes dependency updates. This phase also moves the project baseline to Python 3.14, so that CI tests a current interpreter pair (3.14 and 3.15) rather than a release that is already in security-only maintenance.

### Current limitations (observed on `ci/quality-gates` at `485d430`)

- There is no `.github/` directory: no workflows and no Dependabot configuration.
- Verification has only ever run on Apple Silicon macOS with Python 3.13. Linux and Python 3.14/3.15 are unverified.
- `tests/test_repo_docs.py` finds shells with `shutil.which`. On a host without zsh (for example the GitHub Ubuntu image), the zsh cases are silently dropped from the parametrisation instead of being reported as skipped.
- `tests/test_packaging.py` skips all packaging tests when `uv` is not on `PATH`, so a misconfigured CI host could report success without running them.
- `uv audit` reports one known advisory in the current lockfile: `pygments 2.19.2` (PYSEC-2026-2987 / CVE-2026-4539, fixed in 2.20.0). Pygments is a development-only transitive dependency (via pytest).

## What Changes

- **BREAKING:** the minimum supported Python becomes **3.14**. This changes `requires-python`, Ruff `target-version`, mypy `python_version`, the classifiers, the lockfile (re-locked with minimal churn) and the README installation and development text. Application behaviour and the version (`0.1.0`) are unchanged. The only source edit is required by `ruff format` under the `py314` target: two `except (A, B):` clauses in `src/jwt_util.py` become the equivalent PEP 758 form `except A, B:`.
- A targeted lockfile update of `pygments` only, so that the audit gate starts green.
- Add `.github/workflows/ci.yml` (workflow name `CI`). It runs on pull requests targeting `main`, on pushes to `main` and on manual dispatch, with five jobs (no macOS job, so routine validation never waits for macOS runner capacity):
  - **Quality** (Ubuntu, 3.14): lockfile check, locked sync, then Ruff lint, Ruff format and mypy, each reported independently;
  - **Tests**, an explicit two-entry matrix on Ubuntu 24.04 x86_64 with Python 3.14 and 3.15. The 3.14 job installs zsh (if missing) and requires real bash and zsh;
  - **Packaging** (Ubuntu, 3.14): the packaging tests and `uv build`;
  - **CI result**: an aggregate that fails unless every required job succeeded.
- Add `.github/workflows/macos.yml` (`macOS compatibility`): the default suite on macOS 26 arm64 with Python 3.14, run only by manual dispatch and kept out of `CI result`, so GitHub's macOS arm64 capacity cannot block pull requests. An earlier draft required a macOS job; on PR #10 GitHub never allocated it a runner, and it was abandoned.
- Add `.github/workflows/audit.yml`: `uv audit --locked` on dependency-changing pull requests, pushes to `main`, a weekly schedule (Monday 09:00 IST) and manual dispatch. Advisory findings and service failures produce different messages, and both fail the workflow. It is not part of `CI result`.
- Add `.github/dependabot.yml`: weekly grouped version updates for `uv` and `github-actions`, with a cooldown, limits on open pull requests and no auto-merge.
- Least-privilege, SHA-pinned, fork-safe workflows. uv 0.14.0 is installed with **mandatory checksum verification** using pinned, independently verified SHA-256 values.
- Platform-aware tool requirements in tests:
  - in CI, `uv` and `bash` are required everywhere, and `zsh` is required on macOS and wherever zsh coverage is explicitly requested (`DEV_UTILS_REQUIRE_ZSH`, set by the designated Ubuntu 3.14 job);
  - a missing optional tool (zsh on other Linux jobs, any tool locally) is a visible skip;
  - shell cases are always collected.
- Classifiers: `Programming Language :: Python :: 3.14` after local verification; `:: 3.15` only after the hosted 3.15 job has passed; no 3.13 claim.
- README: one CI status badge, plus a concise extension of the existing Development section.

## Capabilities

### New Capabilities

- `continuous-integration`: automated verification of pull requests and `main`. It covers triggers, required checks and their aggregation, the tested interpreter and platform matrix, locked and offline execution, verified tool installation, packaging verification in CI, workflow security, and working-tree integrity.
- `dependency-maintenance`: detecting known vulnerabilities in locked dependencies (on change, on schedule and on demand), and automated, reviewable dependency-update proposals.

### Modified Capabilities

- `developer-tooling`: two added requirements; existing ones are unchanged. One documents CI in the README (badge, tested platforms, the Python 3.14 minimum, auditing and updates). The other defines how tests that need external tools behave locally and in CI, per platform.
- `tool-packaging`: the Descriptive package metadata requirement changes from `Requires-Python: >=3.13` and a 3.13-only classifier to `>=3.14` and classifiers for exactly the CI-verified Python minor versions.

## Impact

- **New files:** `.github/workflows/ci.yml`, `.github/workflows/audit.yml`, `.github/workflows/macos.yml`, `.github/dependabot.yml`.
- **Changed configuration:** `pyproject.toml` (Python minimum, Ruff and mypy targets, classifiers) and `uv.lock` (re-lock for 3.14, then pygments).
- **Changed tests:** `tests/helpers.py` (tool requirement helper), `tests/test_fixtures.py` (helper tests), `tests/test_repo_docs.py` (always-collected shell cases), `tests/test_packaging.py` (uv requirement, metadata expectations).
- **Changed documentation:** `README.md` (badge, pipx example interpreter, Development section).
- **Local environment:** `.venv` is recreated with Python 3.14. There are no global changes.
- **Unchanged:** application behaviour (`src/` only has the formatter rewrite above), runtime dependency ranges, Ruff rule selection, mypy strictness, pytest configuration, `MANIFEST.in`, and archived OpenSpec changes.
- **External services:** GitHub Actions (hosted runners and cache), the OSV API (through `uv audit`), PyPI and the Astral download mirror, and Dependabot.
- **Repository settings** (not changed by this phase, documented for the owner): Dependabot alerts and security updates; later, branch protection requiring `CI result`.

### Compatibility changes

- **Dropped:** Python 3.13. Installing on 3.13 now fails at resolution time because of `Requires-Python: >=3.14`.
- **Claimed after verification:** Python 3.14 (baseline) and 3.15 on Linux x86_64, tested automatically by CI; Apple Silicon macOS as locally verified, with an optional manually dispatched macOS workflow. No hosted macOS result is claimed until that workflow has actually passed.
- **Not claimed:** Windows, Linux arm64, macOS x86_64, PyPy, free-threaded builds and pre-release Pythons.

## Non-goals

These are out of scope: application feature changes and JWT or Git behaviour changes; Windows support; self-hosted runners; Docker; release and PyPI automation; version bumping; auto-merge; auto-formatting commits; coverage services or thresholds; additional task runners; a README redesign or `CONTRIBUTING.md`; changes to repository settings or branch protection; dependency upgrades other than the Python 3.14 re-lock and the targeted pygments fix; OpenSpec validation in CI.
