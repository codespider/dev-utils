# Spec Delta

## MODIFIED Requirements

### Requirement: Runtime and development dependencies are separated
The distribution's runtime dependencies SHALL be exactly `click` and `pyjwt` with the `crypto` extra. Runtime dependencies SHALL NOT include test, lint, type-checking or task-runner tooling, nor CLI, process, Git or terminal-rendering libraries that no installed command imports. Test, lint and type-checking tooling SHALL be declared in a development dependency group that is not installed with the wheel.

#### Scenario: Wheel metadata excludes dev tools
- **WHEN** the built wheel's `METADATA` is inspected
- **THEN** no `Requires-Dist` entry names `pytest`, `ruff`, `mypy`, `invoke`, `typer`, `plumbum`, `parse`, `gitpython` or `rich`

#### Scenario: Exact runtime dependencies
- **WHEN** the built wheel's `METADATA` is inspected
- **THEN** its `Requires-Dist` entries name exactly `click` and `pyjwt[crypto]`, with no environment markers that would add further packages

#### Scenario: Lockfile is consistent
- **WHEN** `uv lock --check` is run
- **THEN** it exits 0

### Requirement: Wheel contents
The built wheel SHALL contain the `jwt_util` module and the `git_branch_cleanup`, `git_common` and `repo_organizer` packages, plus the project licence, and SHALL NOT contain tests, a `cli` tasks package, or legacy packaging files from the `scripts` repository.

#### Scenario: Required modules are present
- **WHEN** the built wheel's file list is inspected
- **THEN** it contains `jwt_util.py` and files under `git_branch_cleanup/`, `git_common/` and `repo_organizer/`, and a licence file in its metadata directory

#### Scenario: Unwanted files are absent
- **WHEN** the built wheel's file list is inspected
- **THEN** no entry starts with `tests/`, `cli/` or `repo/`, and no entry is named `setup.py`, `Pipfile`, `Pipfile.lock`, `Makefile`, `main.py` or `tasks.py`

## ADDED Requirements

### Requirement: Descriptive package metadata
The distribution metadata SHALL include the summary "Command-line utilities for Git repository management, safe branch cleanup and JWT inspection and verification.", `README.md` as a Markdown long description, repository and issue-tracker URLs, keywords, and only classifiers that are accurate. The name `dev-utils`, version `0.1.0` and `Requires-Python: >=3.13` SHALL be unchanged.

#### Scenario: Summary and long description
- **WHEN** the built wheel's `METADATA` is inspected
- **THEN** it contains the summary above, `Description-Content-Type: text/markdown`, and a body that starts with the content of `README.md`

#### Scenario: Project URLs and keywords
- **WHEN** the built wheel's `METADATA` is inspected
- **THEN** it contains `Project-URL` entries for the repository and the issue tracker, and a `Keywords` entry

#### Scenario: Accurate classifiers
- **WHEN** the built wheel's `Classifier` lines are inspected
- **THEN** they include `Programming Language :: Python :: 3.13` and `Programming Language :: Python :: 3 :: Only`, name no other Python minor version, and include no `License ::` classifier

#### Scenario: Identity unchanged
- **WHEN** the built wheel's `METADATA` is inspected
- **THEN** it contains `Name: dev-utils`, `Version: 0.1.0` and `Requires-Python: >=3.13`

### Requirement: Source distribution contents
The source distribution SHALL contain `pyproject.toml`, `uv.lock`, `README.md`, `LICENSE`, every packaged module, and the complete test suite including shared fixtures and helpers. It SHALL NOT contain Git metadata, virtual environments, caches, bytecode, temporary or editor files, IDE metadata, `.envrc`, OpenSpec planning files or the removed `cli` package.

#### Scenario: Complete test suite in the sdist
- **WHEN** the source distribution is listed
- **THEN** it contains every tracked `tests/*.py` file, including `tests/conftest.py`, `tests/helpers.py` and `tests/organizer_support.py`, and it contains `uv.lock`

#### Scenario: Unwanted files are absent from the sdist
- **WHEN** a source distribution built from a checkout containing `__pycache__` directories, `.pyc` files, `.pytest_cache`, `.mypy_cache` and `.ruff_cache` is listed
- **THEN** no entry is under `.git/`, `.venv/`, `.idea/`, `openspec/`, `src/cli/`, or any cache or `__pycache__/` directory, and no entry ends in `.pyc`, `.pyo` or `~`, or is named `.envrc` or `.DS_Store`

### Requirement: Source distribution is usable on its own
The default test suite SHALL pass from an extracted source distribution after its development dependencies are installed with `uv sync --locked`, without access to the original Git checkout.

#### Scenario: Default tests from the extracted sdist
- **GIVEN** the source distribution extracted into a temporary directory that is not inside any Git repository, with a separate temporary environment created by `uv sync --locked`
- **WHEN** `uv run --frozen pytest -q` is run in the extracted directory
- **THEN** it exits 0 with no failures and no skipped tests

### Requirement: Wheel is reproducible from the source distribution
A wheel built from the extracted source distribution SHALL contain the same files, console entry points and metadata as a wheel built from the checkout, and its installed commands SHALL work.

#### Scenario: Rebuild from sdist
- **GIVEN** the source distribution extracted into a temporary directory
- **WHEN** a wheel is built from it with `uv build --wheel`
- **THEN** its file list, `entry_points.txt` and `METADATA` equal those of the wheel built from the checkout

#### Scenario: Rebuilt wheel is functional
- **GIVEN** the wheel rebuilt from the sdist, installed into a fresh temporary virtual environment
- **WHEN** `jwt-decode --help`, `git-branch-cleanup --help` and `repo --help` are run from a directory outside any checkout
- **THEN** each exits 0
