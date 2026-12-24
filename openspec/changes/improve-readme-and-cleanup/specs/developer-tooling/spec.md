# Spec Delta

## MODIFIED Requirements

### Requirement: Documented development workflow
`README.md` SHALL have a short Development section after the user-facing sections that directs contributors to `docs/development.md`. `docs/development.md` SHALL document setup with `uv sync --locked`, every quality-gate command, the Python version, runtime versus development dependencies, packaging verification and building, the local formatting command, and which commands run offline and which may download dependencies. No `CONTRIBUTING.md` SHALL be added.

#### Scenario: Quality-gate commands are documented
- **WHEN** `docs/development.md` is read
- **THEN** it contains `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run ruff format .`, `uv run mypy src tests`, `uv run pytest -q`, `uv run pytest -m packaging` and `uv build`, and the README Development section links to it

#### Scenario: Offline and network commands are distinguished
- **WHEN** `docs/development.md` is read
- **THEN** it states that the lint, format, type-check and default test commands run offline after `uv sync --locked`, and that `uv sync`, `uv lock`, `uv build` and `uv run pytest -m packaging` may need to download dependencies

#### Scenario: End-user documentation is preserved
- **WHEN** the documentation is read after a restructuring
- **THEN** the usage, behaviour, limitations and exit-status documentation of `repo`, `git-branch-cleanup` and `jwt-decode` is still present, either in `README.md` or in that command's guide under `docs/`, and no particular order of command sections is required

### Requirement: Documented continuous integration
`README.md` SHALL show exactly one CI status badge near the top, for the `CI` workflow on `main` of `codespider/dev-utils`, linking to that workflow. `docs/development.md` SHALL state the Python 3.14 minimum, the tested Python versions and operating systems (only those already verified), how the dependency audit runs and that it needs network access, and how automated dependency updates are handled.

#### Scenario: Single CI badge
- **WHEN** `README.md` is read
- **THEN** exactly one status badge appears before the first level-2 heading, its image refers to `.github/workflows/ci.yml` on branch `main` of `codespider/dev-utils`, and it links to that workflow's GitHub Actions page

#### Scenario: Tested platforms are stated without over-claiming
- **WHEN** `docs/development.md` is read
- **THEN** it states Python 3.14 as the minimum, distinguishes the Linux environments tested automatically by CI, Apple Silicon macOS verified locally, and the optional manually triggered macOS workflow, claims no platform result that has not been observed, and states that Windows is not tested

#### Scenario: Audit and updates are documented
- **WHEN** `docs/development.md` is read
- **THEN** it contains the local audit command `uv audit --locked`, states that the audit queries an external advisory service, and states that Dependabot proposes grouped weekly updates that are never merged automatically
