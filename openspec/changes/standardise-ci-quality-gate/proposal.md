# Proposal: Standardise the CI quality gate

## Why

All of the owner's repositories are moving to one reusable branch protection ruleset that requires a single check named `CI result`. dev-utils is the reference implementation. Its gate already fails closed, but it reports only "a required job finished with 'failure'" without naming the job, stops at the first failure, and checks a separately maintained job count rather than the named jobs it depends on.

## What Changes

- `CI result` evaluates each required job by name and reports every unsuccessful job with its result.
- It fails when a required result is missing, empty or not exactly `success`, when no required jobs are configured, or when its dependency list and its named required list disagree.
- It runs with no token permissions.
- The concurrency policy is unchanged (it already meets the standard). Its guarantees are recorded explicitly, including that a superseded run never counts as a pass.
- The mandatory jobs are unchanged: quality, every Linux test matrix combination, and packaging. The dependency audit and the manual macOS workflow stay outside the aggregate.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `continuous-integration`: the aggregate result semantics and the superseded-run guarantees.

## Impact

- `.github/workflows/ci.yml`: the `ci-result` job only.
- No application code, dependency, lockfile, trigger, runtime or matrix changes.
- Branch protection keeps requiring the same check name, `CI result`.
