# continuous-integration Specification

## Purpose

Defines how dev-utils changes are verified automatically on GitHub-hosted infrastructure before and after they reach `main`. It covers the quality gates, the tested interpreters and platforms, packaging verification, result aggregation and workflow security, so that a contributor gets the same checks on every pull request without running anything locally.

## Requirements

### Requirement: CI triggers
The primary CI workflow SHALL run for pull requests targeting `main`, for pushes to `main` and on manual dispatch. It SHALL NOT run on pushes to other branches, on `pull_request_target`, or on a schedule.

#### Scenario: Pull request to main
- **WHEN** a pull request targeting `main` is opened or updated
- **THEN** the CI workflow runs once for the pull request's head commit

#### Scenario: Feature branch push without a pull request
- **WHEN** a commit is pushed to a branch other than `main` that has no open pull request
- **THEN** the CI workflow does not run automatically

#### Scenario: Feature branch with an open pull request
- **WHEN** a commit is pushed to a branch that has an open pull request targeting `main`
- **THEN** exactly one CI workflow run is started for that commit

#### Scenario: Manual verification
- **WHEN** a maintainer dispatches the CI workflow manually for a ref
- **THEN** the full CI workflow runs against that ref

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

### Requirement: Locked dependency installation
CI SHALL fail if `pyproject.toml` and `uv.lock` disagree. CI SHALL install dependencies only from the lockfile and SHALL NOT regenerate, update or commit the lockfile.

#### Scenario: Stale lockfile
- **GIVEN** a change that edits the dependencies in `pyproject.toml` without updating `uv.lock`
- **WHEN** CI runs
- **THEN** the lockfile check fails, the dependent checks do not run, and the run fails

#### Scenario: Lockfile is never rewritten
- **WHEN** any CI job completes
- **THEN** `uv.lock` and every other tracked file in the job's checkout are unmodified

### Requirement: Working-tree integrity
Every CI job that checks out the repository SHALL fail if any tracked file has staged or unstaged modifications at the end of the job. The check SHALL run even when an earlier check in the job failed, as long as the checkout succeeded. Ignored build outputs and caches SHALL NOT cause failures. CI SHALL NOT commit, push, format or fix files.

#### Scenario: A step modifies a tracked file
- **GIVEN** a step that rewrites a tracked file
- **WHEN** the job reaches its integrity check
- **THEN** the job fails and the log names the modified file

#### Scenario: Ignored build output
- **WHEN** a job creates ignored files such as `dist/` or caches
- **THEN** the integrity check passes

### Requirement: Static quality gates in CI
CI SHALL run the repository-wide Ruff lint check, the Ruff format check and mypy over `src` and `tests`, using the project configuration unchanged. Each check SHALL report its own result once the environment is installed. A failure in one SHALL NOT prevent the others from running, and any failure SHALL fail the run. CI SHALL NOT fix or reformat files.

#### Scenario: Several independent failures in one run
- **GIVEN** a change that introduces both a Ruff lint violation and a mypy type error
- **WHEN** CI runs
- **THEN** both the lint failure and the type error are reported in the same run, and the run fails

#### Scenario: Unformatted file
- **GIVEN** a change containing a file that `ruff format` would rewrite
- **WHEN** CI runs
- **THEN** the format check fails, names the file, and the file is not modified

#### Scenario: Environment setup failure
- **WHEN** locked dependency installation fails
- **THEN** the lint, format and type checks are not attempted, and the run fails

### Requirement: Tested interpreter and platform matrix
The required CI workflow SHALL run the complete default test suite on Linux x86_64 with every supported CPython minor version (3.14 and 3.15). Each combination SHALL report independently, and one combination's failure SHALL NOT cancel the others. Identical patch versions are not required. Required CI SHALL NOT depend on macOS runner availability, and SHALL NOT test pre-release, free-threaded or PyPy interpreters, or Windows.

#### Scenario: Failure on one Python version
- **GIVEN** a change that fails only on Python 3.15
- **WHEN** CI runs
- **THEN** the 3.15 combination fails, the 3.14 combination runs to completion and reports its own result, and the run fails

#### Scenario: Interpreter in use matches the matrix
- **WHEN** a matrix combination runs the test suite
- **THEN** the job log shows that the interpreter used by `uv sync`, `uv run` and pytest has the combination's Python minor version, and the job fails if uv would select or download any other interpreter

#### Scenario: Runner architecture matches the job
- **WHEN** a test job runs
- **THEN** the job log shows the intended architecture (x86_64 for the required Linux jobs, arm64 for the optional macOS job), and a mismatch fails the job

#### Scenario: macOS runner shortage
- **WHEN** no macOS runner is available
- **THEN** required CI for pull requests and `main` is unaffected, because it schedules no macOS job

### Requirement: Native zsh coverage in required CI
One designated required Linux test job SHALL install zsh from the runner's package repositories if it is missing, and SHALL require both bash and zsh so that the README shell function is executed by real bash and zsh interpreters on every pull request. No other packages SHALL be installed for this purpose.

#### Scenario: Designated job
- **WHEN** the designated Linux test job runs
- **THEN** the bash and zsh shell-function tests run and pass, and none of them is skipped

#### Scenario: zsh unavailable in the designated job
- **GIVEN** zsh cannot be found in the designated job
- **WHEN** the default test suite runs
- **THEN** the zsh tests fail rather than skip

### Requirement: Optional macOS verification
A separate workflow SHALL run the default test suite on macOS arm64 with the baseline Python only when a maintainer dispatches it manually. It SHALL apply the same pinned and checksum-verified uv, locked offline installation, interpreter and architecture checks, shell requirements (bash and zsh required) and working-tree integrity check as required CI. It SHALL NOT run automatically and SHALL NOT be part of the aggregate CI result. Its failures SHALL be reported in its own run.

#### Scenario: Pull request or push
- **WHEN** a pull request is opened or updated, or a commit is pushed
- **THEN** no macOS job is scheduled

#### Scenario: Manual dispatch
- **WHEN** a maintainer dispatches the macOS workflow
- **THEN** it runs the default test suite on macOS arm64 with Python 3.14 and reports success or failure in that workflow run only

### Requirement: Default tests run offline in CI
After locked installation, CI SHALL run the default test suite with uv in offline mode. CI SHALL rely on the suite's own test isolation for application-level network access and SHALL NOT supply credentials, secrets or a developer's shell configuration to the tests.

#### Scenario: No package downloads during tests
- **WHEN** the default test suite runs in CI
- **THEN** uv performs no package index access and the suite still passes

#### Scenario: Tests need no secrets
- **WHEN** CI runs for a pull request from a fork
- **THEN** the test jobs complete without access to repository secrets

### Requirement: Skipped tests are visible in CI
CI test runs SHALL report the reason for every skipped test in the job log. CI SHALL NOT hard-code expected test counts.

#### Scenario: A test is skipped
- **WHEN** a test is skipped during a CI run
- **THEN** the job log lists the test and its skip reason

### Requirement: Packaging verification in CI
CI SHALL run the packaging tests and build the wheel and source distribution on every run. It SHALL fail if either cannot be built, if their contents or metadata are wrong, or if any installed console command (`git-branch-cleanup`, `repo`, `jwt-decode`) fails `--help` from outside the source checkout. Built distributions SHALL NOT be published.

#### Scenario: Missing console entry point
- **GIVEN** a change that removes a console script from the project metadata
- **WHEN** CI runs
- **THEN** the packaging job fails, naming the missing command

#### Scenario: Missing distribution content
- **GIVEN** a change that stops a test module from being included in the source distribution
- **WHEN** CI runs
- **THEN** the packaging job fails

#### Scenario: Nothing is published
- **WHEN** the packaging job succeeds
- **THEN** no distribution is uploaded to any package index or other external service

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

### Requirement: Least-privilege workflow permissions
Every workflow SHALL default to read-only repository contents permission and SHALL request no other permission unless a documented need exists. Workflows SHALL NOT use `pull_request_target`, personal access tokens, or repository secrets, and SHALL NOT write to the repository. Checkouts SHALL NOT persist credentials.

#### Scenario: Fork pull request
- **WHEN** a pull request is opened from a fork
- **THEN** CI runs with a read-only token and no secrets, and every required job can still succeed

#### Scenario: Dependabot pull request
- **WHEN** Dependabot opens a pull request
- **THEN** CI runs without secrets or write permissions, and every required job can still succeed

#### Scenario: Persisted credentials
- **WHEN** any job checks out the repository
- **THEN** no Git credential remains configured in the checkout for later steps

### Requirement: Pinned third-party actions
Every action a workflow uses that is not defined in this repository SHALL be referenced by a full 40-character commit SHA, with a comment naming the corresponding release.

#### Scenario: Action reference format
- **WHEN** a workflow file is inspected
- **THEN** every `uses:` reference to an external action is a full commit SHA followed by a release-version comment

### Requirement: Verified tool installation
CI SHALL install uv at a pinned version and SHALL verify each downloaded uv archive against a SHA-256 checksum pinned in the workflow, failing on mismatch or when no pinned checksum exists for the runner's platform. Workflows SHALL NOT download and execute installation scripts.

#### Scenario: Checksum mismatch
- **WHEN** the downloaded uv archive does not match the pinned checksum
- **THEN** the job fails before any project command runs

#### Scenario: Unpinned platform
- **WHEN** a job runs on a platform for which no checksum is pinned
- **THEN** uv installation fails instead of proceeding unverified

### Requirement: Untrusted input is not executed
Workflow steps SHALL NOT interpolate pull request titles, bodies, branch names, commit messages or other attacker-controllable event data directly into shell commands.

#### Scenario: Malicious branch name
- **GIVEN** a pull request from a branch whose name contains shell metacharacters
- **WHEN** CI runs
- **THEN** no workflow step evaluates the branch name as shell code

### Requirement: Bounded job execution
Every CI job SHALL have an explicit timeout, and no required check SHALL be marked as allowed to fail.

#### Scenario: Hung job
- **WHEN** a job exceeds its timeout
- **THEN** the job fails and the aggregate check fails

### Requirement: Diagnosable CI environment
Each job SHALL print the Python version, uv version, Git version and runner operating system and architecture it uses. It SHALL NOT print the complete environment or any secret.

#### Scenario: Environment summary
- **WHEN** a CI job's log is read
- **THEN** it shows the Python, uv and Git versions and the operating system and architecture, and contains no full environment dump

### Requirement: Dependency cache does not weaken guarantees
CI MAY cache downloaded packages and build artefacts. The cache SHALL be isolated by operating system, architecture, Python version and lockfile content. CI SHALL NOT cache the virtual environment, credentials, test-generated files or built distributions, and SHALL produce the same result with a cold cache.

#### Scenario: Cold cache
- **WHEN** CI runs with no cache available
- **THEN** every job installs from the lockfile and produces the same result as with a warm cache

#### Scenario: Lockfile change
- **WHEN** `uv.lock` changes
- **THEN** a cache saved for the previous lockfile is not restored as an exact match

### Requirement: Self-contained aggregate check
The aggregate check SHALL run whenever the workflow runs, even when required jobs did not succeed. It SHALL fail when no required jobs are configured or when the jobs it depends on differ from its named required jobs. It SHALL need no checkout, dependency installation, third-party action or token permission, and SHALL time out within five minutes.

#### Scenario: Required list drifts from dependencies
- **WHEN** a job is added to the aggregate's dependencies but not to its named required jobs, or the reverse
- **THEN** the aggregate check fails and reports both lists

#### Scenario: Minimal footprint
- **WHEN** the aggregate job definition is inspected
- **THEN** it has no checkout or action step, an empty permission set and a timeout of at most five minutes
