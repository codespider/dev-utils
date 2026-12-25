# Proposal: Manage GitHub repository settings from `repo`

## Why

Developers who maintain several GitHub repositories repeat the same UI clicks (for example, delete merged branches) and cannot easily audit them afterwards. An OpenTofu module was explored (branch `feat/opentofu-github-repository-module`, left untouched) but needs HCL, infrastructure tooling, state and per-repository imports. A small, stateless Python command that uses the user's existing `gh` login removes that friction.

A shell loop over `gh repo edit` cannot give the valuable parts: a diff before any change, idempotence, multi-repository selection with paginated discovery and exclusions, minimal PATCH payloads, change detection between plan and write, read-back verification, classified errors, and a stable JSON and exit-code contract for CI.

Success criterion: after installing dev-utils and running `gh auth login`, these work with no further setup:

```bash
repo settings plan owner/repository
repo settings apply owner/repo1 owner/repo2
repo settings apply --owner owner --all --config settings.toml
```

## What Changes

- New `repo settings` group in the existing `repo` CLI: `audit`, `plan`, `apply`. No new executable and no change to `ls`, `status`, `clone`, `pull`.
- Zero configuration: the only managed setting is `delete_branch_on_merge = true`. Everything else is opt-in.
- Target selection shared by all three commands: positional `OWNER/REPO...`, `--owner` shorthand, `--all` (authenticated user when `--owner` is omitted), `--exclude`, `--include-forks`.
- Optional `--config FILE` in **TOML** (standard-library `tomllib`, no new dependency) with strict validation, per-repository overrides and `baseline = true` opt-in.
- Minimal `PATCH /repos/{owner}/{repo}` payloads, appliability reporting from the permissions GitHub returns, change detection before writing, post-write verification.
- `--json` output and an exit-code contract extending `repo`'s (adds `3` = audit drift).
- Docs: `docs/repo-settings.md` and short pointers from `README.md` and `docs/repo.md`.

### Phasing (each phase is usable and tested)

1. **Core**: group, explicit repositories, `gh` client, baseline, shared comparison, audit/plan/apply, confirmation, change detection, verification.
2. **Configuration and discovery**: TOML config and overrides, `--owner/--all/--exclude/--include-forks`, `--json`.
3. **Docs and validation**: packaging, installed smoke test, documentation, full regression.

### Out of scope

Branch protection and rulesets (separate change `add-github-branch-protection`, which depends on this one), repository creation/deletion/archival/transfer/rename/visibility, descriptions, topics, collaborators, secrets, environments, GitHub Enterprise Server, other Git hosts, state or plan files, concurrency, rollback, plugins, glob/regex exclusions, `has_discussions` (not accepted by the current repository PATCH schema), configuration migrations.

## Capabilities

### New Capabilities

- `github-repository-settings`: selection, configuration, baseline, audit/plan/apply, permissions, `gh` access, batch behaviour, output and exit codes.

### Modified Capabilities

- `repository-organizer`: the subcommand list and exit-status requirements gain `settings` and the audit drift status.
- `tool-packaging`: wheel contents include `repo_organizer.settings`. Runtime dependencies are unchanged.

## Impact

- New: `src/repo_organizer/settings/` (`__init__`, `cli`, `github`, `config`, `service`), `tests/test_settings_*.py`, `docs/repo-settings.md`.
- Edited at implementation: `src/repo_organizer/cli.py` (one `add_command`), `pyproject.toml` (`packages` gains `repo_organizer.settings`; no dependency change, `uv.lock` unchanged), `README.md` and `docs/repo.md` (pointers), packaging and CLI tests that enumerate subcommands or wheel contents.
- No CI workflow change; the new tests run in the existing jobs and are covered by the aggregate `CI result`.
- **Active changes** (not modified): `standardise-ci-quality-gate` touches only `ci.yml`. `improve-readme-and-cleanup` rewrites `README.md` and `docs/repo.md`; it does not block development or testing here. Only the README and `docs/repo.md` pointer edits need coordinating at integration (rebase onto whichever lands first). The spec deltas touch different requirements.
