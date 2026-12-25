# github-repository-settings Specification

## Purpose

Audit, plan and apply a small, documented set of GitHub repository settings across one or many remote repositories through the authenticated GitHub CLI, statelessly, with explicit confirmation, drift detection and post-write verification.

## Requirements

### Requirement: Settings commands
The system SHALL provide `repo settings audit`, `repo settings plan` and `repo settings apply`, each accepting zero or more `REPOS` arguments, `--owner`, `--all`, `--exclude` (repeatable), `--include-forks`, `--config FILE` and `--json`; `apply` SHALL also accept `--yes`. All three SHALL compute differences with one shared comparison function. `audit` and `plan` SHALL never send a non-GET request. The commands SHALL work on GitHub.com using only an authenticated GitHub CLI.

#### Scenario: Read-only commands never mutate
- **GIVEN** a stubbed GitHub boundary that records every request
- **WHEN** `audit` and `plan` run for a repository that needs changes
- **THEN** every recorded request is a GET

#### Scenario: Audit and plan agree
- **GIVEN** the same repository state and configuration
- **WHEN** `audit` and `plan` run with `--json`
- **THEN** the per-repository `changes` lists are identical

### Requirement: Repository selection
Targets SHALL be chosen only explicitly: positional `OWNER/REPO` arguments (or bare `REPO` with `--owner`), or `--all`. Targets SHALL be de-duplicated case-insensitively and processed in case-insensitive sorted order. Invalid or ambiguous selections SHALL exit 2 before any request is made.

#### Scenario: Several owners
- **WHEN** the user runs `repo settings plan a/x b/y`
- **THEN** both repositories are planned in one summary

#### Scenario: Owner shorthand
- **WHEN** the user runs `repo settings plan --owner a x y`
- **THEN** `a/x` and `a/y` are planned

#### Scenario: Owner conflict
- **WHEN** the user runs `repo settings plan --owner a b/x`
- **THEN** it exits 2 and names the conflict

#### Scenario: Case-insensitive duplicates
- **WHEN** the user runs `repo settings plan Owner/Repo owner/repo`
- **THEN** the repository is processed once

#### Scenario: No target
- **WHEN** the user runs `repo settings apply` with no repositories, `--owner` or `--all`
- **THEN** it exits 2 with usage guidance and sends no request

#### Scenario: Ambiguous combinations
- **WHEN** the user combines positional repositories with `--all`, uses `--exclude` or `--include-forks` without `--all`, or gives `--owner` alone
- **THEN** it exits 2 and explains which options conflict

### Requirement: Owner-wide discovery
`--all` SHALL select the non-archived repositories owned by `--owner`, or by the authenticated user when `--owner` is omitted, and SHALL NOT select repositories merely accessible through organisations. Discovery SHALL follow pagination to the end and SHALL exclude forks unless `--include-forks` is given. `--exclude` SHALL accept exact bare or `OWNER/REPO` names, case-insensitively. Excluded, archived and fork repositories SHALL be listed with their reason.

#### Scenario: Pagination and filtering
- **GIVEN** an owner with 250 repositories across three pages, including archived repositories and forks
- **WHEN** the user runs `repo settings plan --owner o --all --exclude o/skip --exclude other`
- **THEN** all non-archived, non-fork repositories except `o/skip` and `o/other` are planned, and the rest are listed as not selected with a reason

#### Scenario: Authenticated-user shorthand
- **WHEN** the user runs `repo settings plan --all`
- **THEN** only repositories owned by the authenticated user are selected, including private ones

### Requirement: Selection boundary and repository identity
Each repository SHALL be inspected under the name it was selected by. GitHub's answer SHALL be accepted only if its `full_name` equals that name apart from letter case and, for a discovered repository, its repository ID equals the discovery ID. Anything else SHALL be failed with both names and not written; the user reselects the canonical name deliberately.

#### Scenario: Transferred between discovery and inspection
- **GIVEN** discovery for owner `o` lists `o/a`, but `GET repos/o/a` returns `full_name` `other/b`
- **WHEN** `apply --yes --all` runs
- **THEN** `o/a` is failed with both names, no request is sent for `other/b`, nothing is written and the exit status is 1

#### Scenario: Replaced after discovery
- **GIVEN** `GET repos/o/a` returns a different repository ID than discovery did
- **THEN** `o/a` is failed as replaced and nothing is written

#### Scenario: Explicit redirect
- **GIVEN** the user named `o/a` and GitHub resolves it to `x/a`
- **THEN** it is failed with a hint to select `x/a` explicitly, and nothing is written

#### Scenario: Case-only difference
- **GIVEN** the user named `O/REPO` and GitHub reports `o/repo` with the same ID
- **THEN** the repository is processed under `o/repo`

#### Scenario: Explicit archived repository or fork
- **WHEN** an explicitly named repository is archived, or is a fork
- **THEN** the archived repository is reported as skipped without failing the run, and the fork is processed normally

### Requirement: Local validation before any request
Command-line arguments and the configuration file SHALL be fully validated before the first GitHub request, including discovery and `GET /user`.

#### Scenario: Invalid configuration with discovery
- **GIVEN** `--all --config bad.toml` where the file has an unknown key
- **THEN** it exits 2 and the recorded GitHub requests are empty

### Requirement: Safe repository identifiers
Owner and repository names SHALL be validated against GitHub's character rules before use and SHALL reach `gh` only as separate arguments.

#### Scenario: Invalid identifiers
- **WHEN** an argument is `owner`, `a/b/c`, `a/..`, `a/b?x=1` or a URL
- **THEN** it exits 2 and no request is made

### Requirement: Built-in baseline
Without a configuration file, the only managed setting SHALL be `delete_branch_on_merge = true`. The baseline SHALL NOT create, read or modify rulesets, change merge methods, or disable any feature.

#### Scenario: Zero-configuration plan
- **GIVEN** a repository with `delete_branch_on_merge` false and every other setting arbitrary
- **WHEN** `plan` runs without `--config`
- **THEN** the only change is `delete_branch_on_merge false -> true`, and no endpoint other than the repository is requested

#### Scenario: Compliant repository
- **GIVEN** `delete_branch_on_merge` is already true and reported by GitHub
- **WHEN** `apply` runs
- **THEN** exactly one GET is sent for it, no confirmation is requested and nothing is written

### Requirement: Configuration file
`--config FILE` SHALL load TOML with the standard library parser into a document with `version = 1`, optional `baseline` (boolean, default `false`), an optional `[repository]` table and optional `[overrides."OWNER/REPO".repository]` tables. Configuration SHALL never be discovered automatically, and no configuration dependency SHALL be added.

#### Scenario: Explicit file only
- **GIVEN** a settings file inside the target repository
- **WHEN** `plan` runs without `--config`
- **THEN** that file is ignored

### Requirement: Configuration validation
Unknown keys or tables at any level (including `protection`), wrong types, a missing or unsupported `version`, an override key that is not `OWNER/REPO`, duplicate keys and invalid TOML SHALL exit 2 naming the key path, before any request is made.

#### Scenario: Strict validation
- **WHEN** the file has `has_wikis = false`, `has_wiki = "no"`, `version = 2`, a missing `version`, a duplicate key, `has_discussions = true`, or a `[protection]` table
- **THEN** each exits 2 with the offending key path and no request is made

### Requirement: Configuration semantics
With a file, only explicitly configured settings SHALL be managed, plus the baseline when `baseline = true`. Omitted keys SHALL leave the setting untouched and `false` SHALL be a real value. Overrides SHALL be matched case-insensitively and merged key by key over the top-level values.

#### Scenario: Partial configuration
- **GIVEN** a file containing only `[repository]` with `has_wiki = false`
- **WHEN** `plan` runs
- **THEN** only `has_wiki` is compared; `delete_branch_on_merge` is not

#### Scenario: Explicit false
- **GIVEN** `allow_merge_commit = false` and the setting currently true
- **THEN** the plan includes `allow_merge_commit true -> false`

#### Scenario: Override
- **GIVEN** top-level `has_wiki = false`, `has_projects = false` and an override for `o/r` with `has_projects = true`
- **THEN** for `o/r` `has_wiki` is desired false and `has_projects` true

#### Scenario: Baseline opt-in
- **GIVEN** `baseline = true` and `[repository] has_wiki = false`
- **THEN** both `delete_branch_on_merge` and `has_wiki` are compared

#### Scenario: Incompatible merge strategies
- **GIVEN** a file disabling `allow_squash_merge` and `allow_merge_commit` while the repository currently has only those two enabled
- **THEN** that repository fails preflight with a message that one merge method must remain enabled, evaluated on the resulting state, and no PATCH is sent for it

### Requirement: Supported repository settings
The system SHALL manage exactly `delete_branch_on_merge`, `allow_squash_merge`, `allow_merge_commit`, `allow_rebase_merge`, `allow_auto_merge`, `allow_update_branch`, `has_issues`, `has_wiki` and `has_projects` through `PATCH /repos/{owner}/{repo}`. A PATCH body SHALL contain only the properties that differ and SHALL NOT be built from a full response.

#### Scenario: Minimal payload
- **GIVEN** only `delete_branch_on_merge` differs
- **WHEN** `apply --yes` runs
- **THEN** exactly one PATCH is sent with body `{"delete_branch_on_merge": true}`

#### Scenario: Setting not applicable
- **GIVEN** GitHub answers 422 for `has_projects = true`
- **THEN** that repository is reported failed with GitHub's message and other repositories continue

### Requirement: Incomplete verification
A repository SHALL be `compliant` only when every managed setting was reported by GitHub and matches. An unreported managed setting SHALL be listed as `unreadable`, never written, and never counted as compliant. With no differences it makes the status `incomplete`; with differences the status stays `changes`. `incomplete` SHALL be counted separately in every output.

#### Scenario: Nothing readable
- **GIVEN** the only managed setting is not reported
- **WHEN** `audit` runs
- **THEN** the repository is `incomplete`, `compliant` is 0, and the exit status is 3

#### Scenario: Partly readable
- **GIVEN** two managed settings, one differing and one unreported
- **WHEN** `apply --yes` runs
- **THEN** only the differing one is sent, the repository is `applied`, and the unreported one is still listed as unreadable

#### Scenario: Plan does not fail
- **GIVEN** an `incomplete` repository
- **WHEN** `plan` runs
- **THEN** it says compliance could not be verified and exits 0

#### Scenario: Apply cannot verify convergence
- **GIVEN** a repository with an unreadable managed setting, with or without other readable changes
- **WHEN** `apply --yes` runs
- **THEN** readable changes are still applied and verified and reported `applied`, the unreadable setting is listed, and the exit status is 1

### Requirement: Permission reporting
`audit` and `plan` SHALL work for any repository the user can read. For each repository they SHALL report whether the changes can be applied: `yes` only when the response affirmatively shows administrative permission, `no` when it shows its absence, and `unknown` when permission information is missing. `apply` SHALL treat anything other than `yes` as blocked for that repository, before writing.

#### Scenario: Read-only user
- **GIVEN** a repository whose `permissions.admin` is false
- **THEN** `plan` shows the changes, marks them not appliable, and exits 0; `apply` reports the repository blocked, writes nothing to it and exits 1

#### Scenario: Missing permission data
- **GIVEN** a response without a `permissions` object
- **THEN** appliability is `unknown` and `apply` does not write to that repository

### Requirement: Apply workflow
`apply` SHALL resolve targets, validate configuration, inspect every repository, display one batch plan, request a single confirmation, write, verify and print a summary. If nothing needs changing it SHALL send no mutation and ask nothing. Normally a changed repository costs four requests (inspect, pre-write re-read, PATCH, verify) and a compliant one a single request; these counts are performance guidance, not a public contract.

#### Scenario: Single confirmation for a batch
- **GIVEN** three repositories need changes
- **WHEN** the user runs `apply` and answers yes once
- **THEN** exactly one prompt is shown and all three are updated

#### Scenario: Compliant repositories are not rewritten or re-read
- **GIVEN** one changed and one compliant repository
- **WHEN** `apply --yes` runs
- **THEN** the compliant repository receives no write and no pre-write or verification read

#### Scenario: Idempotent
- **WHEN** `apply --yes` runs twice against scripted responses reflecting the first write
- **THEN** the second run sends only GET requests

### Requirement: Confirmation and unattended use
`--yes` SHALL skip the prompt. Without `--yes` and without an interactive terminal, `apply` SHALL exit 2 without mutating. Declining SHALL exit 1 without mutating.

#### Scenario: Decline
- **WHEN** the user answers no
- **THEN** no non-GET request is sent and the exit status is 1

#### Scenario: Unattended without --yes
- **GIVEN** stdin is not a terminal and changes are needed
- **THEN** `apply` exits 2, states that `--yes` is required, and sends no mutation

### Requirement: Verification and change detection
Immediately before writing a repository, `apply` SHALL re-read it and compare GitHub's immutable repository ID, the owner, the administrative permission and the managed settings with what the plan used. If any differ, the repository SHALL be skipped with the reason and nothing written to it.

#### Scenario: Stale settings
- **GIVEN** a managed setting changed on GitHub between planning and writing
- **THEN** the repository is skipped as `changed since plan`, nothing is written to it, and the exit status is 1

#### Scenario: Repository identity changed
- **GIVEN** the name now resolves to a repository with a different ID (deleted and recreated, or transferred)
- **THEN** the repository is skipped with an identity-changed reason and nothing is written

#### Scenario: Permission lost
- **GIVEN** `permissions.admin` is no longer true at the pre-write read
- **THEN** the repository is skipped as blocked and nothing is written

### Requirement: Post-write verification
After writing, `apply` SHALL re-read the repository and verify that its repository ID and owner/name are unchanged (apart from letter case) and that every written value matches. Only after every value and the identity are confirmed SHALL it be `applied`; otherwise it SHALL be `unverified` with expected and last observed values.

#### Scenario: Identity differs after the write
- **GIVEN** the post-write read returns a different repository ID or name, with matching values
- **THEN** the repository is reported `unverified`, counted as failed, and the exit status is 1

#### Scenario: Verification catches a silent no-op
- **GIVEN** GitHub accepts a PATCH but the re-read value is unchanged
- **THEN** the repository is reported `unverified`, counted as failed, and the exit status is 1

### Requirement: Bounded verification retries
A written value that is absent or not yet visible SHALL be re-read at most three more times, after 0.5, 1 and 2 seconds, stopping at the first success. The PATCH SHALL never be repeated, and identity changes and GitHub failures SHALL NOT be retried.

#### Scenario: Stale first read
- **GIVEN** the first re-read still shows the old value and the second shows the new one
- **THEN** the repository is `applied`, exactly one PATCH was sent, and one 0.5 second wait occurred

#### Scenario: Permanent mismatch or absence
- **GIVEN** four re-reads never show the new value
- **THEN** the repository is `unverified`, the message distinguishes an observed wrong value from an absent setting, and the exit status is 1

### Requirement: Global failures stop the run
Authentication failure or an exhausted rate limit SHALL stop all further requests, whether during inspection or writing. No prompt SHALL be shown and no planned change written; pending and unprocessed repositories SHALL be `not-attempted` with inspection results preserved, and the exit status SHALL be 1.

#### Scenario: Fatal failure during inspection
- **GIVEN** repository A needs changes and repository B answers 429 or 401 during inspection
- **WHEN** `apply` runs
- **THEN** no further request is sent, nothing is prompted or written, A is `not-attempted` with its planned changes shown, B is `failed`, and the exit status is 1

#### Scenario: Rate limit stops writes
- **GIVEN** a response with `X-RateLimit-Remaining: 0` or `Retry-After`
- **THEN** no further request is sent, the reset time is shown, and unprocessed repositories are listed as not attempted

### Requirement: Batch failure handling
A repository-specific failure SHALL NOT stop other repositories. Partial success SHALL be reported with the actual resulting state. No automatic rollback SHALL be attempted. Processing SHALL be sequential.

#### Scenario: Independent repositories continue
- **GIVEN** the second of three repositories answers 403 on PATCH
- **THEN** the first and third are updated, the second is reported failed, and the exit status is 1

### Requirement: GitHub access through the GitHub CLI
All GitHub traffic SHALL go through one module that runs `gh api` with an argument list, never a shell, with request bodies on stdin. It SHALL NOT read, store, log or print a token, and all error text SHALL be redacted.

#### Scenario: No shell
- **WHEN** a request is made
- **THEN** the subprocess is started with an argument list, `shell` unset, and the JSON body on stdin

#### Scenario: gh missing
- **GIVEN** no `gh` on `PATH`
- **THEN** the command exits 1 with instructions to install GitHub CLI and run `gh auth login`

#### Scenario: Credentials never appear
- **GIVEN** `gh` stderr contains `ghp_...`, `github_pat_...` or `Authorization: Bearer ...`
- **THEN** no output stream or JSON document contains the token text

### Requirement: GitHub error classification
The module SHALL distinguish `gh` missing, not authenticated, repository not found or inaccessible, insufficient permission, rate limit, validation error (422), and transient or network failure, and SHALL state uncertainty where GitHub's response does not identify the cause.

#### Scenario: Not authenticated
- **GIVEN** `gh api` reports HTTP 401
- **THEN** the command exits 1 with an instruction to run `gh auth login` and no later repository is attempted

#### Scenario: Ambiguous 404
- **GIVEN** `GET /repos/o/r` returns 404
- **THEN** the message says the repository does not exist or the account cannot see it

### Requirement: Human output
Output SHALL list, per repository, each change as `~ name old -> new`, notes, skipped items with reasons and appliability, followed by a summary of repositories selected, compliant, changes required, incomplete inspection, applied, write not verified, skipped and failed. Each repository SHALL be counted in exactly one category. Colour SHALL be used only on a terminal. Diagnostics SHALL go to stderr.

#### Scenario: Singular confirmation
- **WHEN** exactly one repository needs changes
- **THEN** the prompt reads `Apply these changes to 1 repository?`

#### Scenario: Human summary
- **WHEN** `plan` runs for two repositories, one compliant
- **THEN** stdout lists `Already compliant` for it and a summary with `Repositories selected 2`

### Requirement: JSON output
With `--json`, stdout SHALL contain exactly one deterministic JSON document with no ANSI codes, prompts or credentials, holding `version`, `command`, `repositories[]` (name, status, appliable, `changes[]` with setting/from/to, `skipped[]` with reason, `unreadable[]` setting names, `errors[]`) and `summary` counts including `incomplete` and `unverified`, counted separately from `failed`.

#### Scenario: Clean and deterministic
- **WHEN** `plan --json` runs twice against the same scripted state
- **THEN** stdout is byte-identical, parses as JSON and contains no escape character, and `apply --json --yes` prints no prompt text on stdout

### Requirement: Exit status contract
Exit status SHALL be: 0 success; 1 a repository failed, was blocked or unverified, apply was declined, or a GitHub or `gh` failure occurred; 2 invalid arguments or configuration; 3 `audit` found drift or could not verify compliance, and nothing failed; 1 also when `apply` leaves a managed setting unreadable; 130 interrupted. `plan` SHALL exit 0 when changes are found.

#### Scenario: Audit drift
- **GIVEN** one of two repositories is non-compliant and none failed
- **THEN** `audit` exits 3 and `plan` exits 0

#### Scenario: Unverifiable compliance
- **GIVEN** a repository is `incomplete` and none drifted or failed
- **THEN** `audit` exits 3

#### Scenario: Failure outranks drift
- **GIVEN** one repository drifts and another failed
- **THEN** `audit` exits 1

#### Scenario: Interrupt
- **WHEN** the user presses Ctrl-C during `apply`
- **THEN** it exits 130, reports which repositories were already changed, and starts no further request
