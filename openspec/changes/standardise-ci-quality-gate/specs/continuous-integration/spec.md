## MODIFIED Requirements

### Requirement: Superseded runs are cancelled
A newer CI run for the same pull request SHALL cancel the older in-progress or pending run. Runs SHALL be grouped by workflow, event and pull request number, never by branch name or commit SHA alone. Runs for different pull requests, pushes to `main` and manual dispatches SHALL NOT cancel one another, and CI concurrency SHALL NOT cancel other workflows.

#### Scenario: New commit on a pull request
- **GIVEN** a CI run in progress for pull request A
- **WHEN** a new commit is pushed to pull request A
- **THEN** the earlier run is cancelled and a run for the new commit proceeds

#### Scenario: Pushes to main are each verified
- **WHEN** two commits are pushed to `main` in quick succession
- **THEN** neither run is cancelled by the other

#### Scenario: Unrelated pull requests
- **WHEN** pull requests A and B are updated at the same time
- **THEN** neither pull request's run cancels the other's

#### Scenario: Forks with the same branch name
- **WHEN** two pull requests from different forks both use the branch name `patch-1`
- **THEN** their CI runs are in different concurrency groups

#### Scenario: Manual dispatch
- **WHEN** two manual CI runs are dispatched
- **THEN** neither is cancelled by the other or by a pull request run

#### Scenario: Other workflows
- **WHEN** CI runs at the same time as the dependency audit or the macOS workflow
- **THEN** CI concurrency cancels neither of them

#### Scenario: Superseded run is not a pass
- **WHEN** a pull request run is cancelled because a newer commit superseded it
- **THEN** its `CI result` is not successful, and only the newer commit's run can make the pull request mergeable

### Requirement: Aggregate CI result
The CI workflow SHALL provide a single aggregate check named `CI result` that succeeds only when every required job (quality, each Linux test matrix combination and packaging) has succeeded. It SHALL check each required job by name, SHALL fail on any other result, including a missing or empty one, and SHALL name every unsuccessful job in its log. The dependency audit and the macOS workflow SHALL NOT be part of it.

#### Scenario: All required jobs pass
- **WHEN** every required job succeeds
- **THEN** the aggregate check succeeds

#### Scenario: One required job fails
- **WHEN** any required job fails
- **THEN** the aggregate check fails and its log names that job

#### Scenario: Required job cancelled or skipped
- **WHEN** a required job is cancelled or skipped
- **THEN** the aggregate check fails rather than being skipped or succeeding

#### Scenario: Missing, empty or unexpected result
- **WHEN** a required job's result is missing, empty or anything other than success
- **THEN** the aggregate check fails and names the job

#### Scenario: Several failures
- **WHEN** two required jobs fail in the same run
- **THEN** the aggregate log names both jobs

## ADDED Requirements

### Requirement: Self-contained aggregate check
The aggregate check SHALL run whenever the workflow runs, even when required jobs did not succeed. It SHALL fail when no required jobs are configured or when the jobs it depends on differ from its named required jobs. It SHALL need no checkout, dependency installation, third-party action or token permission, and SHALL time out within five minutes.

#### Scenario: Required list drifts from dependencies
- **WHEN** a job is added to the aggregate's dependencies but not to its named required jobs, or the reverse
- **THEN** the aggregate check fails and reports both lists

#### Scenario: Minimal footprint
- **WHEN** the aggregate job definition is inspected
- **THEN** it has no checkout or action step, an empty permission set and a timeout of at most five minutes
