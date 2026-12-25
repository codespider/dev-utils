## MODIFIED Requirements

### Requirement: Built-in baseline
The CLI SHALL load packaged default.toml unless given an explicit policy or --baseline-only. The minimal baseline SHALL manage only merged branch deletion.

#### Scenario: Zero-configuration plan
- **WHEN** plan runs without options in a directory with its own default.toml
- **THEN** the installed policy governs repository, branch and security checks

#### Scenario: Compliant repository
- **WHEN** plan runs with --baseline-only on a compliant repository
- **THEN** it makes no ruleset or security requests

## ADDED Requirements

### Requirement: Security policy
The CLI SHALL support enable-only security settings with auto, required and unmanaged modes and per-repository overrides.

#### Scenario: Required feature unavailable
- **WHEN** a required feature is unavailable
- **THEN** no write occurs for that repository
