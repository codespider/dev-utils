# Spec Delta

## ADDED Requirements

### Requirement: Documented continuous integration
`README.md` SHALL show exactly one CI status badge near the top, for the `CI` workflow on `main` of `codespider/dev-utils`, linking to that workflow. The Development section SHALL state the Python 3.14 minimum, the tested Python versions and operating systems (only those already verified), how the dependency audit runs and that it needs network access, and how automated dependency updates are handled.

#### Scenario: Single CI badge
- **WHEN** `README.md` is read
- **THEN** exactly one status badge appears before the first level-2 heading, its image refers to `.github/workflows/ci.yml` on branch `main` of `codespider/dev-utils`, and it links to that workflow's GitHub Actions page

#### Scenario: Tested platforms are stated without over-claiming
- **WHEN** the Development section is read
- **THEN** it states Python 3.14 as the minimum, distinguishes the Linux environments tested automatically by CI, Apple Silicon macOS verified locally, and the optional manually triggered macOS workflow, claims no platform result that has not been observed, and states that Windows is not tested

#### Scenario: Audit and updates are documented
- **WHEN** the Development section is read
- **THEN** it contains the local audit command `uv audit --locked`, states that the audit queries an external advisory service, and states that Dependabot proposes grouped weekly updates that are never merged automatically

### Requirement: Tool-dependent tests are always collected
A test that depends on an external tool (`uv` for packaging tests, `bash` and `zsh` for the documented shell function) SHALL be collected whether or not the tool is installed. Its outcome when the tool is missing SHALL be decided at run time, never by removing the test from collection.

#### Scenario: Shell missing locally
- **GIVEN** `zsh` is not installed and CI mode is off
- **WHEN** the default test suite runs
- **THEN** every zsh case of the shell-function tests is collected and reported as skipped with a reason naming `zsh`

### Requirement: Required tools fail in CI mode
CI mode SHALL be on when the `CI` environment variable is set to a value other than empty, `false` or `0` (compared case-insensitively). In CI mode a missing required tool SHALL fail the test with a message naming the tool. `uv` and `bash` are required on every platform; `zsh` is required on macOS and optional on other platforms. A missing optional tool, or any missing tool outside CI mode, SHALL be reported as a skip naming the tool.

#### Scenario: uv missing in CI
- **GIVEN** `uv` is not on `PATH` and `CI=true`
- **WHEN** the packaging tests run
- **THEN** they fail with a message naming `uv`

#### Scenario: zsh missing on Linux CI
- **GIVEN** a Linux host without `zsh`, `CI=true` and zsh coverage not requested
- **WHEN** the default test suite runs
- **THEN** the zsh cases are reported as skipped with a reason naming `zsh`, and the bash cases run

#### Scenario: zsh missing on macOS CI
- **GIVEN** a macOS host where `zsh` cannot be found and `CI=true`
- **WHEN** the default test suite runs
- **THEN** the zsh cases fail with a message naming `zsh`

#### Scenario: bash missing in CI
- **GIVEN** `bash` cannot be found and `CI=true`
- **WHEN** the default test suite runs
- **THEN** the bash cases fail with a message naming `bash`

#### Scenario: CI explicitly disabled
- **GIVEN** `CI=false` or `CI=0`, and zsh coverage not requested
- **WHEN** a required tool is missing
- **THEN** the affected tests are skipped, not failed

### Requirement: Explicitly requested zsh coverage
When the `DEV_UTILS_REQUIRE_ZSH` environment variable is set to a value other than empty, `false` or `0` (case-insensitive), the zsh shell-function tests SHALL fail if `zsh` cannot be found, regardless of platform or CI mode.

#### Scenario: Requested on Linux without zsh
- **GIVEN** a Linux host without `zsh` and `DEV_UTILS_REQUIRE_ZSH=true`
- **WHEN** the default test suite runs
- **THEN** the zsh cases fail with a message naming `zsh`

#### Scenario: Requested and available
- **GIVEN** `zsh` is installed and `DEV_UTILS_REQUIRE_ZSH=true`
- **WHEN** the default test suite runs
- **THEN** the zsh cases run against the real zsh interpreter

#### Scenario: Request disabled
- **GIVEN** `DEV_UTILS_REQUIRE_ZSH=false` or `0` on a Linux host without `zsh`
- **WHEN** the default test suite runs
- **THEN** the zsh cases follow the normal policy (skipped outside CI mode or on Linux in CI mode)
