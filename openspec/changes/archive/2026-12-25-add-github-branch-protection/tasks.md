# Tasks

Prerequisite: `add-github-repository-settings` is implemented.

## 1. Spike (manual, opt-in, throwaway repositories only)

- [ ] 1.1 Confirm PUT round-trip preserves unknown `pull_request` parameters including `require_extra_approval_for_unattributed_changes`
- [ ] 1.2 Confirm `bypass_actors` visibility for a repository admin and its absence otherwise
- [ ] 1.3 Record the status and wording GitHub returns on a private Free repository, and the behaviour of adding a required check that has never run
- [ ] 1.4 Record results in design.md and decide continue or degrade to create-only

## 2. Implementation

- [ ] 2.1 Extend configuration validation with the `[protection]` table, overrides and cross-field rules
- [ ] 2.2 Implement `rulesets.py`: identification, compatibility blocks, writable-field PUT builder, rule mapping, additive checks, weakening detection, notes
- [ ] 2.3 Integrate modes `auto`/`required`/`unmanaged`, capability classification, POST/PUT, round-trip verification and pre-image printing into plan/audit/apply; `apply --yes` skips weakening
- [ ] 2.4 Tests with a real-shape ruleset fixture: create, idempotent, compatible update, preserved rules/parameters/bypass actors/integration ids, no read-only fields sent, collision, inherited, duplicates, stronger protection kept, weakening refused unattended, plan limits, modes, check warning, round-trip failure, no ruleset calls without `[protection]`

## 3. Documentation and validation

- [ ] 3.1 Add the protection section to `docs/repo-settings.md` (adoption by `name`, preservation, bootstrap order, plan matrix) and write the delta for the settings configuration spec
- [ ] 3.2 Run quality checks, packaging tests and `openspec validate add-github-branch-protection --strict`
