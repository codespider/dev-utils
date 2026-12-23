# tool-packaging Specification

## Purpose

Defines how dev-utils console commands are declared, built and installed so that each command works from an installed wheel, independently of the source checkout, using standard Python tool installers.

## Requirements

### Requirement: Console commands are declared by the distribution
The `dev-utils` distribution SHALL expose exactly the console commands `jwt-decode` and `git-branch-cleanup` through its package metadata, and SHALL NOT expose a command named `git-clean`.

#### Scenario: Entry points in the built wheel
- **WHEN** the wheel is built and its `entry_points.txt` is inspected
- **THEN** it lists `jwt-decode` and `git-branch-cleanup` under `console_scripts` and no `git-clean`

### Requirement: Installation with standard tool installers
The project SHALL be installable from a local checkout with `uv tool install .` and with `pipx install .`, making both commands available, without global installation scripts or shell configuration changes.

#### Scenario: Install with uv
- **WHEN** the user runs `uv tool install .` in the checkout
- **THEN** `git-branch-cleanup --help` and `jwt-decode --help` both exit 0

#### Scenario: Install with pipx
- **WHEN** the user runs `pipx install .` in the checkout
- **THEN** `git-branch-cleanup --help` and `jwt-decode --help` both exit 0

### Requirement: Installed commands run without the source checkout
Commands installed from the built wheel SHALL run in an isolated environment whose working directory is outside the source checkout, without importing anything from the checkout.

#### Scenario: Wheel installed in an isolated environment
- **GIVEN** a wheel built from the checkout and installed into a fresh virtual environment in a temporary directory
- **WHEN** `git-branch-cleanup` is run from a disposable Git repository in another temporary directory
- **THEN** it prints a preview report and exits 0

#### Scenario: Existing JWT command still works
- **GIVEN** the same isolated installation
- **WHEN** `jwt-decode` is run with a valid unsigned test token
- **THEN** it prints the decoded header and payload and exits 0, as before this change

### Requirement: Runtime and development dependencies are separated
Runtime dependencies SHALL NOT include test or lint tooling, nor CLI or process libraries that no installed command imports. Test and lint tooling SHALL be declared in a development dependency group that is not installed with the wheel.

#### Scenario: Wheel metadata excludes dev tools
- **WHEN** the built wheel's `METADATA` is inspected
- **THEN** no `Requires-Dist` entry names `pytest`, `ruff`, `typer`, or `plumbum`

#### Scenario: Lockfile is consistent
- **WHEN** `uv lock --check` is run
- **THEN** it exits 0
