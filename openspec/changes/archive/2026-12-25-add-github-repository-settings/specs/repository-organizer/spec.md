# Spec Delta

## MODIFIED Requirements

### Requirement: Command identity and subcommands
The system SHALL provide a console command named `repo` with subcommands `ls`, `status`, `clone`, `pull` and the group `settings` (subcommands `audit`, `plan`, `apply`). Invoking `repo` without a subcommand SHALL behave exactly like `repo ls`. `repo --help` SHALL list every subcommand and global option. The `settings` subcommands SHALL NOT resolve the repository root, discover local repositories or run Git.

#### Scenario: Bare invocation lists repositories
- **GIVEN** a root containing two repositories
- **WHEN** the user runs `repo --root <root>` and then `repo --root <root> ls`
- **THEN** both invocations exit 0 and produce byte-identical stdout

#### Scenario: Help output
- **WHEN** the user runs `repo --help`
- **THEN** it exits 0 and describes `ls`, `status`, `clone`, `pull`, `settings`, `--root` and `--layout`

#### Scenario: Unknown subcommand
- **WHEN** the user runs `repo frobnicate`
- **THEN** it exits 2 with a usage error on stderr and nothing on stdout

#### Scenario: Settings ignore the local root
- **GIVEN** `REPO_HOME` names a directory that does not exist and the current directory is not a Git repository
- **WHEN** the user runs `repo settings plan --help`, or a settings command with a stubbed GitHub client
- **THEN** no root error is raised and no Git process is started

### Requirement: Exit status conventions
Every `repo` subcommand SHALL exit 0 on success (including policy-based skips), 1 when a Git operation, repository inspection, clone or GitHub operation fails, 2 when the invocation or configuration is invalid before any repository is touched, and 130 when interrupted. `repo settings audit` SHALL additionally exit 3 when it finds drift or cannot verify compliance and no operation failed. Diagnostics SHALL go to stderr and never contain a Python traceback for expected failures.

#### Scenario: Invalid layout value
- **WHEN** the user runs `repo --layout nested ls`
- **THEN** it exits 2 and the error lists `auto`, `flat` and `hierarchical`

#### Scenario: Git missing for a Git-backed subcommand
- **GIVEN** no `git` executable on `PATH`
- **WHEN** the user runs `repo status`
- **THEN** it exits 1 with a message that Git could not be found and no traceback

#### Scenario: Existing commands never exit 3
- **WHEN** any of `ls`, `status`, `clone` or `pull` runs
- **THEN** its exit status is one of 0, 1, 2 or 130
