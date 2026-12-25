# Tasks

## 1. Phase 1: core repository settings

- [x] 1.1 Create `src/repo_organizer/settings/` (`__init__`, `cli`, `github`, `config`, `service`), register the group with one `add_command` line, add `repo_organizer.settings` to `[tool.setuptools] packages`
- [x] 1.2 Implement `github.py`: single `request` runner (argument list, stdin body, timeout, `GH_PROMPT_DISABLED`), response parsing, error classification, token redaction; determine and document the minimum `gh` version for `--slurp`
- [x] 1.3 Implement the pure comparison function: presence-based desired values, baseline, merge-method invariant on the effective result, minimal PATCH payload, appliability from `permissions`
- [x] 1.4 Implement `audit`/`plan`/`apply` for explicit `OWNER/REPO...` with text output, one confirmation, `--yes`, non-interactive refusal, pre-write re-read, verification, summary and exit codes 0/1/2/3/130
- [x] 1.5 Tests (scripted `github.request`, fake `gh` for the subprocess layer): no mutation in audit/plan, minimal payload, compliant repositories not re-read or written, identity (repository ID), ownership and permission drift checks, idempotence, decline exits 1, `--yes`, one prompt, stale plan, verification failure, read-only user, missing permissions, partial failure, auth and rate-limit stop, missing `gh`, redaction, interrupt, runs outside Git with bad `REPO_HOME`; existing tests unchanged and green

## 2. Phase 2: configuration, discovery and JSON

- [x] 2.1 Implement `config.py`: `tomllib` load, strict key/type validation, `version`, `baseline`, override merge, unknown-table messages
- [x] 2.2 Implement selection in `service.py`: identifier validation, `--owner`, `--all`, `--exclude`, `--include-forks`, de-duplication, ordering, paginated discovery, archived/fork handling, conflict errors
- [x] 2.3 Implement `--json` (deterministic, no ANSI, diagnostics on stderr) and terminal-only colour
- [x] 2.4 Tests: selection matrix (single, multiple, multi-owner, shorthand, conflicts, duplicates, 250-repository pagination, exclusions, archived, forks, invalid, none), configuration matrix (none, partial, overrides, explicit false, unknown, types, invalid TOML, duplicates, `[protection]` rejected, merge-method conflict, baseline opt-in), JSON determinism

## 3. Phase 3: documentation, packaging and validation

- [x] 3.1 Write `docs/repo-settings.md` (quick start, prerequisites, baseline and rationale, selection, TOML reference with a minimal and a multi-repository example, supported settings, permissions, exit codes, JSON, troubleshooting, limitations); add short pointers in `README.md` and `docs/repo.md`, coordinating with `improve-readme-and-cleanup` at integration
- [x] 3.2 Update packaging tests: wheel contains `repo_organizer/settings/`, runtime dependencies unchanged, installed `repo settings --help` smoke test from the wheel; confirm the sdist includes new tests and docs
- [x] 3.3 Confirm the permission claims in the docs against real calls
- [x] 3.4 Run `uv lock --check`, Ruff lint and format, mypy, full pytest, `uv run pytest -m packaging` and strict OpenSpec validation; confirm no CI workflow change is needed

## 4. Code review fixes

- [x] 4.1 Selection boundary: validate inspected name and discovered repository ID, reject rename/transfer/redirect/replacement (case-only accepted); post-write identity check
- [x] 4.2 One fatal state across inspection and apply: no prompt or writes after authentication failure or rate limit; pending repositories `not-attempted`
- [x] 4.3 `incomplete` status and `unreadable` settings: never compliant, never written, audit exits 3, consistent JSON, text and summary
- [x] 4.4 Regression tests for all of the above; spec, design and guide updated; full validation rerun

## 5. Live smoke test refinements

- [x] 5.1 Bounded post-write verification (reads at 0, 0.5, 1, 2 s), no repeated PATCH, no retry of identity or GitHub failures, expected/observed diagnostics
- [x] 5.2 Distinct `unverified` summary count; singular/plural confirmation; regression tests, spec and guide updated
