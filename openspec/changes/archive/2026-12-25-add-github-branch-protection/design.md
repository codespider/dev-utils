# Design: Default-branch protection

Research carried over from the original `add-github-repository-settings` design (checked 2026-12-25). Nothing here has been exercised against a live ruleset yet.

## Verified facts

- `PATCH /repos/{owner}/{repo}` accepts `delete_branch_on_merge`, `allow_{squash,merge,rebase}_*`, `allow_auto_merge`, `allow_update_branch`, `has_issues`, `has_wiki`, `has_projects`. **`has_discussions` is not in the PATCH schema**, so it is out of the MVP and rejected by config validation. `has_projects: true` can 422 where an organisation disabled projects.
- The repository list endpoints return `archived`, `fork`, `default_branch`, `permissions`, `full_name`, `private` but **not** merge settings, so each target needs one `GET /repos/{o}/{r}`.
- Rulesets: `GET/POST /repos/{o}/{r}/rulesets`, `GET/PUT .../{id}`. The PUT body accepts only `name, target, enforcement, bypass_actors, conditions, rules`. Responses add read-only `id, source, source_type, node_id, created_at, updated_at, _links, current_user_can_bypass`. `bypass_actors` is returned only to users who can write the ruleset. `enforcement: evaluate` is Enterprise-only. Docs do **not** say whether PUT merges or replaces `rules`, so every PUT sends the complete rules array.
- The `pull_request` rule parameters in the schema include `require_extra_approval_for_unattributed_changes`, `required_reviewers` and `dismissal_restriction`, which a typed client or provider that models only a subset will drop. (This is the OpenTofu loss.)
- Plan matrix (from the earlier evaluation and GitHub docs): rulesets exist for public repositories on Free; private repositories need Pro/Team/Enterprise. `GET /user` returned `plan: null` with a normal token, so plan is never read; capability is inferred from API responses.
- `gh api`: on HTTP error it exits 1, prints the JSON body on stdout and `gh: <message> (HTTP <code>)` on stderr. `-i` adds status line and headers (including rate-limit headers) even on errors. `--paginate --slurp` returns one JSON array of pages but cannot be combined with `--jq`, and with `-i` it mixes headers into stdout, so paginated calls take the status from stderr. Missing login prints "To get started... gh auth login". With a bad token: HTTP 401 "Bad credentials".


## D1. Opt-in, not baseline

Protection is managed only when a `[protection]` table applies to a repository. The earlier idea of a default `deletion` + `non_fast_forward` ruleset is **not** assumed; adding it to the baseline would be a separate, explicit decision. Reasoning kept from the earlier baseline analysis: blocking deletion and force-push is low-disruption; requiring pull requests, approvals, conversation resolution, linear history and checks are workflow policies and stay opt-in; empty `bypass_actors` means an admin who must force-push edits the ruleset first.

Configuration (TOML):

```toml
[protection]
mode = "auto"                  # auto | required | unmanaged
name = "protect-default-branch"
enforcement = "active"         # active | disabled; omitted = preserve (create as active)
prevent_deletion = true
prevent_force_push = true
require_pull_request = true
required_approvals = 0         # 0-10, only with a pull_request rule
require_conversation_resolution = true
require_linear_history = false
strict_status_checks = true
required_checks = ["CI result"]   # additive; entries: "name" or { context = "x", integration_id = 15368 }

[overrides."owner/repo".protection]
mode = "unmanaged"
```

Cross-field rules: `required_approvals`/`require_conversation_resolution` with `require_pull_request = false` is a configuration error; `strict_status_checks` without checks is blocked per repository if no status-check rule exists.

Config-to-rule mapping: `prevent_deletion` -> `deletion`; `prevent_force_push` -> `non_fast_forward`; `require_linear_history` -> `required_linear_history`; `require_pull_request`, `required_approvals`, `require_conversation_resolution` -> the `pull_request` rule (`required_approving_review_count`, `required_review_thread_resolution`); `required_checks`, `strict_status_checks` -> `required_status_checks`.

## D2. Ruleset preservation

1. List `GET .../rulesets?includes_parents=true`; split by `source_type`. Only `Repository`-sourced `branch` rulesets named `protection.name` are candidates; at most one match, else `blocked` (duplicates).
2. `GET .../rulesets/{id}` for the full body. Block if `bypass_actors` is missing, if `conditions.ref_name` is not exactly include `["~DEFAULT_BRANCH"]`/exclude `[]`, or if `enforcement` is not `active`/`disabled`.
3. Build the PUT from the writable fields only. Mapping of config to rules: `prevent_deletion` → `deletion`; `prevent_force_push` → `non_fast_forward`; `require_linear_history` → `required_linear_history`; `require_pull_request`/`required_approvals`/`require_conversation_resolution` → the `pull_request` rule (`required_approving_review_count`, `required_review_thread_resolution`); `required_checks`/`strict_status_checks` → `required_status_checks`. A new `pull_request` rule is created with non-restrictive defaults (0 approvals, all booleans false, all merge methods) for the parameters GitHub requires. Only the specific parameter keys we manage are edited on existing rules; all other rules, parameters (including `require_extra_approval_for_unattributed_changes`) and check `integration_id`s are copied verbatim, and `true`-like protections never become weaker under the baseline.
4. Re-read after write and deep-compare everything not intentionally changed with the pre-image (D3); a mismatch is an error and the pre-image is printed to stderr for manual restore. This is how "safe round-tripping" is verified rather than assumed.
5. Required checks: additive by name (and `integration_id` when given). No check-history lookup (absence there proves nothing); a warning appears whenever a check is newly added, and the docs describe the bootstrap: run the workflow once on the default branch (or a PR), then add the check. Replacing or removing checks is deferred.
6. Overlap/compat notes: inherited rulesets that define the same rule type, `require_linear_history` with merge commits enabled, `allowed_merge_methods` disjoint from enabled repo methods. Legacy branch protection is detected read-only (`GET /branches/{b}/protection` 200) and mentioned as an overlap, never modified.

**Spike and cut-point (first task of this change, manual and opt-in, throwaway repositories only):** confirm on real repositories that (a) a PUT built per step 3 preserves unknown parameters, (b) `bypass_actors` visibility for a repository admin, (c) what GitHub returns on a private Free repository (status and wording of the plan limit), (d) required-check creation before any check has run. If (a) fails, ruleset updates degrade to create-only plus `blocked` for existing rulesets.

## D3. Subscription limits

No plan lookup. `auto` reads the ruleset list; a 200 means "try", an upgrade-worded 403 means `unsupported`, any other failure keeps its own category. A write-time upgrade-worded 403 downgrades to `unsupported` for that repository under `auto` and fails it under `required`. Repository settings never depend on ruleset support. Outcomes: public Free repo → managed; private Free → settings applied, protection `unsupported` (exit 0 under `auto`, 1 under `required`); private Pro/Team, organisations → managed, subject to the actor having admin; inherited rulesets → read-only notes; no admin → `blocked`.

## D4. Weakening

Weakening (removing a rule, lowering approvals, disabling conversation resolution, weaker enforcement) is shown as `weakens` in plan and JSON. Interactive apply lists it in the confirmation; `apply --yes` skips it with a reason and exit status 1. No override flag until a concrete use case justifies one.

## D5. Reuse and permissions

Reuses the base change's `github.py` client and error classification, apply loop (pre-write drift check, verify) and permission reporting; ruleset writes also require repository admin and are blocked when admin is not confirmed. Rulesets add one list call, and one GET per matching ruleset, per protected repository.

## Risks

- Plan-limit wording can drift; fallback is `permission-or-plan-unknown`.
- PUT merge/replace semantics are undocumented; every PUT sends the complete body and is verified.
- Task 1 may show round-tripping is unsafe for existing rulesets; the fallback is create-only.
