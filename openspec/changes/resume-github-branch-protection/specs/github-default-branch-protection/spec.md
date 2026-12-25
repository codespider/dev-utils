## ADDED Requirements

### Requirement: Create-only safety fallback
Until live round-trip preservation is established, the CLI SHALL block all edits to existing rulesets including confirmed interactive edits. It SHALL expose proposed changes and weakening in the plan and JSON. Creation SHALL recheck absence and verify the returned identity and managed values. Protection MAY also constrain allowed_merge_methods and require_extra_approval_for_unattributed_changes.

#### Scenario: Drift in an existing ruleset
- **WHEN** the planned protection differs from an existing ruleset
- **THEN** the CLI reports the differences, exits 1 and sends no mutation to that repository

#### Scenario: Missing ruleset
- **WHEN** creation is confirmed and the target remains unchanged
- **THEN** create once and read back the managed values
