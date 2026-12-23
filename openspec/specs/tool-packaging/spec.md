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
Runtime dependencies SHALL NOT include test or lint tooling, nor CLI, process, Git or terminal-rendering libraries that no installed command imports. Test and lint tooling SHALL be declared in a development dependency group that is not installed with the wheel.

#### Scenario: Wheel metadata excludes dev tools
- **WHEN** the built wheel's `METADATA` is inspected
- **THEN** no `Requires-Dist` entry names `pytest`, `ruff`, `typer`, `plumbum`, `parse`, `gitpython` or `rich`

#### Scenario: Lockfile is consistent
- **WHEN** `uv lock --check` is run
- **THEN** it exits 0

### Requirement: Wheel contents
The built wheel SHALL contain the `jwt_util` module and the `git_branch_cleanup`, `git_common` and `repo_organizer` packages, plus the project licence, and SHALL NOT contain tests, the unpackaged `cli` tasks package, or legacy packaging files from the `scripts` repository.

#### Scenario: Required modules are present
- **WHEN** the built wheel's file list is inspected
- **THEN** it contains `jwt_util.py` and files under `git_branch_cleanup/`, `git_common/` and `repo_organizer/`, and a licence file in its metadata directory

#### Scenario: Unwanted files are absent
- **WHEN** the built wheel's file list is inspected
- **THEN** no entry starts with `tests/`, `cli/` or `repo/`, and no entry is named `setup.py`, `Pipfile`, `Pipfile.lock`, `Makefile` or `main.py`

### Requirement: Licence metadata
The distribution SHALL declare its licence as the SPDX expression `MIT` using PEP 639 metadata, with a build backend version that supports it, and SHALL ship the project's `LICENSE` file in both the wheel and the source distribution. It SHALL NOT also declare licence classifiers.

#### Scenario: Wheel licence metadata
- **WHEN** the built wheel's `METADATA` is inspected
- **THEN** it contains `License-Expression: MIT` and `License-File: LICENSE`, no `Classifier: License ::` line, and the wheel contains the MIT `LICENSE` text under its `.dist-info` directory

#### Scenario: Source distribution licence
- **WHEN** the source distribution is built and listed
- **THEN** it contains `LICENSE` and its `PKG-INFO` contains `License-Expression: MIT`
