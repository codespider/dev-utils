# github-default-branch-protection Specification

## Purpose

Manage a default-branch protection ruleset through `repo settings`, preserving existing rules and never weakening protection silently. Specified but not yet implemented: the change was archived unimplemented at the owner's request.

## Requirements

### Requirement: Protection modes
`protection.mode` SHALL be `auto` (default when protection is managed), `required` or `unmanaged`. Under `auto`, a repository whose rulesets cannot be established SHALL still receive its repository settings and the protection SHALL be reported as unsupported or skipped. Under `required`, that repository SHALL fail preflight (exit 1) and receive no changes. Under `unmanaged`, no ruleset SHALL be created, modified, disabled or deleted.

#### Scenario: Auto on an unsupported plan
- **GIVEN** the ruleset endpoint answers 403 with GitHub's "upgrade" wording for a private repository
- **WHEN** `apply --yes` runs in `auto` mode
- **THEN** the repository settings are applied, the protection is reported as `unsupported` with the reason, and the exit status is 0

#### Scenario: Required on an unsupported plan
- **GIVEN** the same response and `mode = "required"`
- **THEN** no request mutates that repository and it is reported failed with exit status 1

#### Scenario: Unmanaged
- **GIVEN** `mode = "unmanaged"` for `o/r` through an override
- **THEN** no ruleset endpoint is called for `o/r`

#### Scenario: Unclear 403 is not a plan limit
- **GIVEN** the ruleset endpoint answers 403 without upgrade wording
- **THEN** it is reported as insufficient permission or unknown, never as an unsupported plan

### Requirement: Protection is opt-in
Protection SHALL be managed only for repositories whose effective configuration has a `protection` table.

#### Scenario: Opt-in only
- **GIVEN** a repository whose effective configuration has no `protection` table
- **THEN** no ruleset endpoint is called for it

### Requirement: Managed ruleset identity
The managed ruleset SHALL be the repository-level `branch` ruleset whose `name` equals `protection.name` (default `protect-default-branch`). Setting `protection.name` to an existing ruleset's name is the only adoption mechanism. A same-named ruleset SHALL be updated only if its conditions are exactly include `["~DEFAULT_BRANCH"]` with no exclusions; otherwise the operation SHALL be `blocked` and nothing written. Repeated runs SHALL NOT create a second ruleset.

#### Scenario: No protection table, no ruleset calls
- **GIVEN** a configuration without `[protection]`, or no configuration
- **THEN** no ruleset endpoint is called for any repository

#### Scenario: Create when absent
- **GIVEN** the repository has no ruleset with the managed name and the configuration sets `prevent_deletion` and `prevent_force_push` to true
- **WHEN** `apply --yes` runs
- **THEN** one POST creates a `branch` ruleset with `enforcement: active`, conditions include `["~DEFAULT_BRANCH"]`, rules `deletion` and `non_fast_forward`, and an empty `bypass_actors` list

#### Scenario: Idempotent
- **WHEN** `apply --yes` runs a second time
- **THEN** it reports compliant and sends no POST or PUT

#### Scenario: Name collision with a different scope
- **GIVEN** a ruleset with the managed name that also targets `refs/heads/release/*`
- **THEN** the operation is blocked, nothing is written, and the message suggests choosing another `protection.name`

#### Scenario: Default branch name is not assumed
- **GIVEN** the default branch is `trunk`
- **THEN** the request uses `~DEFAULT_BRANCH`, not a literal branch name

#### Scenario: Never delete or touch legacy protection
- **WHEN** any plan or apply runs
- **THEN** no DELETE request is sent and no `/branches/*/protection` endpoint is called with a non-GET method

### Requirement: Inherited rulesets are read-only
Rulesets whose `source_type` is not `Repository` SHALL be read for reporting only and never modified.

#### Scenario: Inherited rulesets
- **GIVEN** an organisation ruleset also applies to the repository
- **THEN** it is listed as inherited, is never PUT or DELETEd, and an overlapping rule is reported as an overlap note

### Requirement: Safe ruleset updates
Before updating, the system SHALL GET the ruleset by id and build the PUT body from that response restricted to the writable fields (`name`, `target`, `enforcement`, `bypass_actors`, `conditions`, `rules`). Rules and parameters it does not manage, including unknown ones, SHALL be copied unchanged, and `bypass_actors` and `enforcement` preserved unless configured. If `bypass_actors` is absent from the response, the update SHALL be blocked.

#### Scenario: Unmanaged rules and parameters survive
- **GIVEN** an existing ruleset with a `required_signatures` rule and a `pull_request` rule containing `require_extra_approval_for_unattributed_changes: true`
- **WHEN** the plan adds `required_linear_history`
- **THEN** the PUT body contains the `required_signatures` rule, the unchanged `pull_request` parameters including that key, the original bypass actors, and no `id`, `source`, `source_type`, `node_id`, `created_at`, `updated_at` or `_links`

#### Scenario: Bypass actors unreadable
- **GIVEN** the GET response has no `bypass_actors`
- **THEN** the update is blocked with an explanation and no PUT is sent

### Requirement: Ruleset round-trip verification
After a PUT the ruleset SHALL be re-read and everything not intentionally changed SHALL equal the pre-update copy. Any difference SHALL be reported as an error with exit status 1, and the pre-update JSON SHALL be printed to stderr so the user can restore it.

#### Scenario: Round-trip verification failure
- **GIVEN** the re-read ruleset lacks a parameter that was present before the PUT
- **THEN** the repository is reported failed with the lost parameter named and the exit status is 1

### Requirement: Never weaken silently
Protection keys omitted from configuration SHALL leave the ruleset unchanged. A configured value that would remove a rule, lower `required_approvals`, disable conversation resolution or set `enforcement` to a weaker value SHALL be shown as `weakens` in plan and JSON. Interactive `apply` SHALL list it in the confirmation; `apply --yes` SHALL skip it with a reason. No override flag SHALL exist.

#### Scenario: Stronger existing protection is preserved
- **GIVEN** an existing managed ruleset with 2 required approvals and a configuration that does not set `required_approvals`
- **THEN** the plan does not change the approval count

#### Scenario: Weakening is refused unattended
- **GIVEN** `required_approvals = 0` configured and 2 approvals currently required
- **THEN** the plan marks the change `weakens`, interactive apply shows it in the confirmation, and `apply --yes` skips it with a reason and exits 1

### Requirement: Additive required checks
Configured required checks SHALL be added to the ruleset and existing ones SHALL never be removed. An empty `required_checks` list SHALL change nothing.

#### Scenario: Required checks are additive
- **GIVEN** the ruleset requires `lint` (integration 15368) and the config lists `CI result`
- **THEN** the PUT contains both checks and `lint` keeps its `integration_id`

#### Scenario: Empty list
- **GIVEN** `required_checks = []`
- **THEN** existing required checks are unchanged

### Requirement: Required status check warnings
Configured required checks SHALL be passed through by name (optionally `{context, integration_id}`) without checking GitHub's recent check history. Whenever a check is newly added, plan and the confirmation SHALL warn that a check that never reports blocks merging until a workflow produces it. The documentation SHALL describe the bootstrap order: let the workflow run once, then add the check.

#### Scenario: Warning on first addition
- **WHEN** a plan adds `CI result` as a required check
- **THEN** the output includes the warning and no request queries commit statuses or check runs

### Requirement: Compatibility notes
Plan SHALL report, as notes that do not alter the exit status, when the resulting `require_linear_history` conflicts with enabled merge commits, or when an existing pull request rule's `allowed_merge_methods` shares no method with the resulting enabled repository merge methods.

#### Scenario: Linear history with merge commits enabled
- **GIVEN** `require_linear_history = true` and `allow_merge_commit` remains true
- **THEN** the plan includes a note that merge commits cannot be used

### Requirement: Protection configuration
The configuration file SHALL accept an optional `[protection]` table (and `[overrides."OWNER/REPO".protection]`) with keys `mode`, `name`, `enforcement`, `prevent_deletion`, `prevent_force_push`, `require_pull_request`, `required_approvals`, `require_conversation_resolution`, `require_linear_history`, `strict_status_checks` and `required_checks`, validated as strictly as the `repository` table. `true` SHALL ensure a rule exists and `false` SHALL remove it; omitted keys SHALL leave it untouched.

#### Scenario: Invalid combination
- **WHEN** `require_pull_request = false` is combined with `required_approvals = 1`
- **THEN** the command exits 2 naming both keys

#### Scenario: Unknown key
- **WHEN** `[protection]` contains `prevent_delete = true`
- **THEN** the command exits 2 naming `protection.prevent_delete`
