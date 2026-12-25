## MODIFIED Requirements
### Requirement: Configuration file
`--config FILE` SHALL load TOML with the standard library parser into a document with `version = 1`, optional `baseline` (boolean, default `false`), an optional `[repository]` table, optional protection tables at global and per-repository scope and optional `[overrides."OWNER/REPO".repository]` tables. Configuration SHALL never be discovered automatically, and no configuration dependency SHALL be added.

#### Scenario: Explicit file only
- **GIVEN** a settings file inside the target repository
- **WHEN** `plan` runs without `--config`
- **THEN** that file is ignored

### Requirement: Configuration validation
Unknown keys or tables at any level, wrong types, a missing or unsupported `version`, an override key that is not `OWNER/REPO`, duplicate keys and invalid TOML SHALL exit 2 naming the key path, before any request is made.

#### Scenario: Strict validation
- **WHEN** the file has `has_wikis = false`, `has_wiki = "no"`, `version = 2`, a missing `version`, a duplicate key, `has_discussions = true`, or an invalid protection mode
- **THEN** each exits 2 with the offending key path and no request is made
