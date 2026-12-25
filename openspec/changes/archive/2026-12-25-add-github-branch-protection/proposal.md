# Proposal: Default-branch protection for `repo settings`

## Why

Ordinary repository settings (`add-github-repository-settings`) leave the most valuable guard, protecting the default branch from deletion and force-push and requiring CI, unmanaged. GitHub rulesets are the modern mechanism, but they are the riskiest part of the original design: updates replace nested structures, GitHub's docs do not say whether PUT merges or replaces `rules`, the plan matrix differs for public and private repositories, and an earlier OpenTofu evaluation lost `require_extra_approval_for_unattributed_changes` because the provider did not model it. This was split out so the settings tool can ship without any ruleset code.

**Depends on** `add-github-repository-settings` being implemented first (target selection, TOML configuration loading, the `gh` client, apply workflow and exit codes).

## What Changes

- Optional `[protection]` table in the TOML configuration (and per-repository `protection` overrides).
- Default-branch rulesets (`~DEFAULT_BRANCH`) managed through the repository rulesets API with modes `auto | required | unmanaged`.
- Safe updates: full GET, writable-field PUT, preservation of unmanaged rules/parameters/bypass actors, post-write round-trip verification, blocked operations with reasons.
- Additive required status checks with a bootstrap warning.
- Plan-capability handling from API responses (no plan lookup).
- Unattended weakening is refused; there is no override flag.
- Protection is opt-in: **zero-configuration operation never calls a ruleset endpoint**. Whether to later add `deletion`/`non_fast_forward` to the baseline is an open decision for the owner and is not assumed here.

## Capabilities

### New Capabilities

- `github-default-branch-protection`: ruleset-based default-branch protection for `repo settings`.

### Modified Capabilities

None at proposal time. At implementation the `[protection]` table extends the configuration schema owned by `github-repository-settings`; that delta is written when this change is applied, once the base spec is archived.

## Impact

- New: `src/repo_organizer/settings/rulesets.py`, config validation for `[protection]`, `tests/test_settings_rulesets.py`, a docs section in `docs/repo-settings.md`.
- No new runtime dependency.
- **Starts with a manual, opt-in spike on throwaway repositories** (see design). Nothing has been run against GitHub for this proposal.
