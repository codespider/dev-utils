## Why

The archived add-github-branch-protection proposal was never implemented. Settings-only compliance says nothing about protection.

## What Changes

Resume the original design with its create-only fallback. Audit existing rules, create missing repository rulesets on explicit configuration and verify writes. Keep the current no-file baseline.

## Capabilities

### Modified Capabilities

- github-repository-settings: accept protection configuration.
- github-default-branch-protection: block existing ruleset mutations until a live preservation test is authorised.

## Impact

Settings CLI, tests, TOML example and guide. No new dependencies.
