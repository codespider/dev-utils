## Why

Running without a file previously skipped the policy used by these projects.

## What Changes

Package default.toml and use it for all settings commands. Preserve a minimal baseline flag and custom policy replacement. Add enable-only security controls.

## Capabilities

### Modified Capabilities

- github-repository-settings: shared default and security policy.

## Impact

Breaking change for unattended apply. Audit or plan before upgrading automation. The default assumes CI result is available.
