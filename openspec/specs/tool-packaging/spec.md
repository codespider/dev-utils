# tool-packaging Specification

## Purpose

Defines how dev-utils console commands are declared, built and installed so that each command works from an installed wheel, independently of the source checkout, using standard Python tool installers.

## Requirements

### Requirement: Console commands are declared by the distribution
The `dev-utils` distribution SHALL expose exactly the console commands `jwt-decode`, `git-branch-cleanup` and `repo` through its package metadata, and SHALL NOT expose a command named `git-clean` or `repo1`.

#### Scenario: Entry points in the built wheel
- **WHEN** the wheel is built and its `entry_points.txt` is inspected
- **THEN** its `console_scripts` section lists exactly `jwt-decode`, `git-branch-cleanup` and `repo`, and neither `git-clean` nor `repo1`

### Requirement: Installation with standard tool installers
The project SHALL be installable from a local checkout with `uv tool install .` and with `pipx install .`, making all three commands available, without global installation scripts, symlinks created outside the installer's own directories, or shell configuration changes.

#### Scenario: Install with uv
- **WHEN** the user runs `uv tool install .` in the checkout
- **THEN** `git-branch-cleanup --help`, `jwt-decode --help` and `repo --help` all exit 0

#### Scenario: Install with pipx
- **WHEN** the user runs `pipx install .` in the checkout
- **THEN** `git-branch-cleanup --help`, `jwt-decode --help` and `repo --help` all exit 0

#### Scenario: No shell configuration changes
- **GIVEN** a temporary `HOME` containing `.zshrc` and `.bashrc`
- **WHEN** the project is installed with either installer
- **THEN** both files are byte-for-byte unchanged

### Requirement: Installed commands run without the source checkout
Commands installed from the built wheel SHALL run in an isolated environment whose working directory is outside the source checkout, without importing anything from the checkout or from the legacy `scripts` repository.

#### Scenario: Wheel installed in an isolated environment
- **GIVEN** a wheel built from the checkout and installed into a fresh virtual environment in a temporary directory
- **WHEN** `git-branch-cleanup` is run from a disposable Git repository in another temporary directory
- **THEN** it prints a preview report and exits 0

#### Scenario: Existing JWT command still works
- **GIVEN** the same isolated installation
- **WHEN** `jwt-decode` is run with a valid unsigned test token
- **THEN** it prints the decoded header and payload and exits 0, as before this change

#### Scenario: Repository organizer runs from the installed wheel
- **GIVEN** the same isolated installation and a temporary root containing one disposable flat repository and one hierarchical repository
- **WHEN** `repo --root <temporary root> ls` is run from a directory outside the checkout
- **THEN** it prints exactly the two absolute repository paths and exits 0

#### Scenario: Installed modules come from the environment
- **GIVEN** the same isolated installation
- **WHEN** the installed interpreter reports the file locations of `jwt_util`, `git_branch_cleanup`, `git_common` and `repo_organizer`
- **THEN** every location is inside the virtual environment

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
The built wheel SHALL contain the `jwt_util` module and the `git_branch_cleanup`, `git_common`, `repo_organizer` and `repo_organizer.settings` packages, plus the project licence, and SHALL NOT contain tests, a `cli` tasks package, or legacy packaging files from the `scripts` repository.

#### Scenario: Required modules are present
- **WHEN** the built wheel's file list is inspected
- **THEN** it contains `jwt_util.py` and files under `git_branch_cleanup/`, `git_common/`, `repo_organizer/` and `repo_organizer/settings/`, and a licence file in its metadata directory

#### Scenario: Settings subpackage works from an installed wheel
- **GIVEN** the wheel is installed in an isolated environment outside the checkout
- **WHEN** `repo settings --help` runs
- **THEN** it exits 0 and lists `audit`, `plan` and `apply`

#### Scenario: Unwanted files are absent
- **WHEN** the built wheel's file list is inspected
- **THEN** no entry starts with `tests/`, `cli/` or `repo/`, and no entry is named `setup.py`, `Pipfile`, `Pipfile.lock`, `Makefile`, `main.py` or `tasks.py`

### Requirement: Licence metadata
The distribution SHALL declare its licence as the SPDX expression `MIT` using PEP 639 metadata, with a build backend version that supports it, and SHALL ship the project's `LICENSE` file in both the wheel and the source distribution. It SHALL NOT also declare licence classifiers.

#### Scenario: Wheel licence metadata
- **WHEN** the built wheel's `METADATA` is inspected
- **THEN** it contains `License-Expression: MIT` and `License-File: LICENSE`, no `Classifier: License ::` line, and the wheel contains the MIT `LICENSE` text under its `.dist-info` directory

#### Scenario: Source distribution licence
- **WHEN** the source distribution is built and listed
- **THEN** it contains `LICENSE` and its `PKG-INFO` contains `License-Expression: MIT`

### Requirement: Descriptive package metadata
The distribution metadata SHALL include the summary "Command-line utilities for Git repository management, safe branch cleanup and JWT inspection and verification.", `README.md` as a Markdown long description, repository and issue-tracker URLs, keywords, and only classifiers that are accurate. The name `dev-utils` and version `0.1.0` SHALL be unchanged, and `Requires-Python` SHALL be `>=3.14`.

#### Scenario: Summary and long description
- **WHEN** the built wheel's `METADATA` is inspected
- **THEN** it contains the summary above, `Description-Content-Type: text/markdown`, and a body that starts with the content of `README.md`

#### Scenario: Project URLs and keywords
- **WHEN** the built wheel's `METADATA` is inspected
- **THEN** it contains `Project-URL` entries for the repository and the issue tracker, and a `Keywords` entry

#### Scenario: Accurate classifiers
- **WHEN** the built wheel's `Classifier` lines are inspected
- **THEN** they include `Programming Language :: Python :: 3 :: Only` and a `Programming Language :: Python :: 3.N` classifier for exactly the supported Python minor versions that have passed verification (3.14 and 3.15), name no other Python minor version (in particular not 3.13), and include no `License ::` or `Operating System ::` classifier

#### Scenario: Classifiers follow verification
- **GIVEN** a Python minor version that has not yet passed its verification (local for the 3.14 baseline, the hosted CI job for 3.15)
- **WHEN** the classifiers are inspected
- **THEN** no classifier names that version

#### Scenario: Identity unchanged
- **WHEN** the built wheel's `METADATA` is inspected
- **THEN** it contains `Name: dev-utils`, `Version: 0.1.0` and `Requires-Python: >=3.14`

#### Scenario: Unsupported interpreter rejected
- **WHEN** an installer resolves the distribution for Python 3.13
- **THEN** the distribution is not selected because of its `Requires-Python` constraint

### Requirement: Source distribution contents
The source distribution SHALL contain `pyproject.toml`, `uv.lock`, `README.md`, `LICENSE`, every `docs/*.md` file, `SECURITY.md` when the repository has one, every packaged module, and the complete test suite including shared fixtures and helpers. It SHALL NOT contain Git metadata, virtual environments, caches, bytecode, temporary or editor files, IDE metadata, `.envrc`, OpenSpec planning files or the removed `cli` package. Documentation files SHALL NOT be added to the wheel.

#### Scenario: Complete test suite in the sdist
- **WHEN** the source distribution is listed
- **THEN** it contains every tracked `tests/*.py` file, including `tests/conftest.py`, `tests/helpers.py` and `tests/organizer_support.py`, and it contains `uv.lock`

#### Scenario: Documentation read by the tests is in the sdist
- **WHEN** the source distribution is listed
- **THEN** it contains every tracked `docs/*.md` file (and `SECURITY.md` when present), so that the documentation tests pass from the extracted sdist

#### Scenario: Documentation is not in the wheel
- **WHEN** the wheel is listed
- **THEN** it contains no `docs/` entry and no `SECURITY.md`, and its file list is otherwise unchanged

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
