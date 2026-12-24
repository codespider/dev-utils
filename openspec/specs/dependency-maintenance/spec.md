# dependency-maintenance Specification

## Purpose

Defines how dev-utils detects known vulnerabilities in its locked dependencies and how dependency updates are proposed. Security problems are surfaced promptly and actionably, and dependency churn stays reviewable and low-noise, with no automatic merging.

## Requirements

### Requirement: Locked dependency vulnerability audit
The project SHALL audit every package in `uv.lock`, both runtime and development dependencies and every platform and Python-version variant, against a public advisory database, without modifying the lockfile. A known advisory affecting a locked version SHALL fail the audit.

#### Scenario: Clean lockfile
- **GIVEN** no locked package version has a known advisory
- **WHEN** the audit runs
- **THEN** it succeeds

#### Scenario: Vulnerable development dependency
- **GIVEN** a locked development-only package version with a known advisory
- **WHEN** the audit runs
- **THEN** it fails and names the package, the locked version, the advisory identifier and the fixed version where one is known

#### Scenario: Lockfile unchanged
- **WHEN** the audit runs
- **THEN** `uv.lock` is unmodified afterwards

### Requirement: Audit triggers
The audit SHALL run for pull requests targeting `main` that change dependency definitions or the audit workflow, on pushes to `main`, on a weekly schedule and on manual dispatch. It SHALL NOT run the test suite.

#### Scenario: Dependency change in a pull request
- **WHEN** a pull request targeting `main` changes `pyproject.toml` or `uv.lock`
- **THEN** the audit runs for that pull request

#### Scenario: Newly published advisory
- **GIVEN** an unchanged `main` whose lockfile contains a version for which an advisory was published after the last run
- **WHEN** the weekly scheduled audit runs
- **THEN** the audit fails and the failure is visible in the repository's Actions history

#### Scenario: Pull request without dependency changes
- **WHEN** a pull request changes neither dependency definitions nor the audit workflow
- **THEN** the audit is not run for that pull request

### Requirement: Audit outages are distinguished from findings
An audit that cannot reach the advisory service SHALL fail, and its log SHALL state that the advisory service was unavailable. It SHALL NOT report success, and SHALL NOT report the outage as a vulnerability.

#### Scenario: Advisory service unreachable
- **WHEN** the advisory service cannot be reached
- **THEN** the audit fails with a message identifying a service or network error, distinct from the message for vulnerability findings

### Requirement: Findings are not silently suppressed
The project SHALL NOT ignore advisories by default, SHALL NOT mark the audit as allowed to fail, and SHALL NOT apply dependency upgrades automatically from the audit. Any advisory that is deliberately ignored SHALL be listed individually by identifier, with a recorded justification.

#### Scenario: Ignored advisory
- **WHEN** an advisory is ignored
- **THEN** the project configuration names that single advisory identifier next to a written justification, and no wildcard or blanket ignore exists

### Requirement: Audit data disclosure
The audit SHALL send only package names, versions and ecosystem identifiers to the advisory service. It SHALL NOT send source code, credentials or repository secrets.

#### Scenario: Audit job secrets
- **WHEN** the audit runs in CI
- **THEN** the job has no repository secrets available and read-only repository permission

### Requirement: Automated dependency update proposals
Dependabot SHALL check weekly for version updates to the uv-managed Python dependencies (through `pyproject.toml` and `uv.lock`) and to the GitHub Actions used by workflows, and SHALL open pull requests for them. It SHALL NOT introduce another dependency manifest or lockfile.

#### Scenario: Python dependency update
- **WHEN** a newer allowed version of a locked Python dependency has been available for longer than the cooldown period
- **THEN** Dependabot opens a pull request updating `uv.lock`, and `pyproject.toml` only where a constraint must change

#### Scenario: Action update
- **WHEN** a newer release of a pinned action is available
- **THEN** Dependabot opens a pull request updating the commit SHA and its release-version comment

### Requirement: Low-noise update policy
Routine version updates SHALL be grouped per ecosystem. Major-version updates SHALL be kept separate from minor and patch groups where the ecosystem supports it. The number of open version-update pull requests SHALL be limited, and routine version updates SHALL wait for a cooldown period after release. The cooldown SHALL NOT delay security updates.

#### Scenario: Several minor updates in one week
- **WHEN** several Python dependencies have minor or patch updates available in the same week
- **THEN** Dependabot proposes them in a single grouped pull request

#### Scenario: Security update during cooldown
- **WHEN** a security advisory affects a locked dependency and Dependabot security updates are enabled
- **THEN** the security update pull request is not delayed by the routine cooldown

### Requirement: Update pull requests are verified and reviewed
Dependency update pull requests SHALL go through the same CI checks as any other pull request. They SHALL NOT be merged automatically, and Dependabot SHALL NOT be granted extra repository permissions or secrets.

#### Scenario: Dependabot pull request
- **WHEN** Dependabot opens an update pull request
- **THEN** the CI workflow (and the audit, when dependencies change) runs on it with read-only permissions, and the pull request stays open until a maintainer merges it
