# Spec Delta

## MODIFIED Requirements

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
