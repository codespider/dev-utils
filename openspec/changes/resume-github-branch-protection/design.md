## Context

Continue the archived 2026-12-25-add-github-branch-protection design. GitHub testing is read-only. The public dev-utils ruleset reports bypass_actors to an administrator, an integration-bound CI result and require_extra_approval_for_unattributed_changes. Private Free repositories returned HTTP 403 asking for an upgrade.

## Decisions

Use the archived create-only fallback. No live PUT preservation experiment was authorised. Existing rulesets can be inspected and compared but all drift blocks writing to that repository. Never send PUT or DELETE. No manual weakening override. Required protection is checked before ordinary settings. Recheck identity and scope before creation, then verify by reading the new ruleset. No rollback across API calls.

## Risks

Hosted creation, non-admin bypass visibility and checks without history remain untested. Concurrent creation cannot be made atomic. Wake up CI before binding checks.
