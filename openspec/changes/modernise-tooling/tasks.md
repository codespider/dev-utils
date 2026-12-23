# Tasks

Work on `chore/modernise-tooling`. Every commit must leave the default tests green. Never run `uv lock --upgrade`, edit `uv.lock` by hand, install anything globally, or touch installed developer tools. No `Co-Authored-By` trailers.

## 1. Planning artifacts and baseline (commit: `docs: define developer tooling modernisation requirements`)

- [x] 1.1 Re-confirm the starting point. Verify that HEAD is `27899fd`, that the only untracked content is `openspec/changes/modernise-tooling/`, and that `uv lock --check` exits 0.
- [x] 1.2 Record the baseline and verify it matches design.md §1:
  - `ruff check .` reports 20 findings;
  - `ruff format --check .` reports 2 files to reformat;
  - default pytest gives 309 passed, 5 deselected, 0 skipped;
  - mypy with the approved config reports 36 findings (13 in src, 23 in tests).
- [x] 1.3 Validate and commit the planning artifacts. Verify that `openspec validate --all --strict` passes and that the commit contains only `openspec/changes/modernise-tooling/**`.

## 2. JWT regression coverage and strict pytest (commit: `test: establish JWT CLI regression coverage`)

- [x] 2.1 Create a fully annotated `tests/test_jwt_decode.py` with these helpers: `unsigned()`, a module-scoped in-memory RSA-2048 key and JWK (`kid` `k1`), `signed()`, and a `run()` helper based on `CliRunner`. Verify that `rg 'PRIVATE KEY' tests` finds nothing.
- [x] 2.2 Add input tests:
  - positional, file and piped stdin;
  - whitespace stripping;
  - no input (exit 2 with the exact message);
  - missing file (exit 2);
  - precedence;
  - a whitespace-only positional token (exit 1);
  - malformed `abc` and `not.a.jwt` (exit 1, one `Error:` line, empty stdout, token absent).
- [x] 2.3 Add output tests: an exact full-stdout comparison covering nested, null, boolean, float, Unicode and custom claims under `--raw`; plus `--help`/`-h`.
- [x] 2.4 Add timestamp tests over `iat`/`exp`/`nbf`/`auth_time`:
  - 0, 1700000000 and `"1700000000"`;
  - `null`, `"abc"`, `"1.5"`, `[1]` and 10**20 printed unchanged;
  - the `true`/`1.9` → epoch 1 quirk;
  - a custom claim `created: 0` left unconverted;
  - `--raw`.
- [x] 2.5 Add verification tests, mocked, with `.invalid` hosts only. Error tests assert only the exit status, one `Error:` line, empty stdout and the absence of the token.
  - Pass/usage cases: inspection of an expired token; `--verify` without `--jwks` (exit 2); success with `--aud`/`--iss`.
  - Exit 1: expired; wrong aud; aud without `--aud`; wrong iss; `alg=none`; unknown kid; JWKS without keys; JWKS `{"nope": 1}`; `urlopen` raising `URLError`/`TimeoutError`; a non-JSON body; non-UTF-8 `--file`.
- [x] 2.6 Add `--strict-markers --strict-config` to pytest `addopts`. Verify that a throwaway test in a temporary directory, using an unregistered marker and run against this config, fails collection, and that `pytest -m packaging --collect-only -q` still selects only the 5 packaging tests.
- [x] 2.7 Verify that `uv run --frozen pytest -q` passes (309 + new tests), and that `tests/test_jwt_decode.py` also passes under the `sandbox-exec` network-deny profile. Then commit.

## 3. Retire legacy tasks (commit: `chore: retire legacy Invoke and Poetry development tasks`)

- [x] 3.1 `git rm src/cli/__init__.py src/cli/tasks.py`. Verify that `src/cli` is gone and that `rg 'cli\.tasks|from cli ' src tests` is empty.
- [x] 3.2 `uv remove invoke`. Verify three things:
  - the runtime dependencies are exactly `pyjwt[crypto]>=2.10.1` and `click>=8.1`;
  - the `uv.lock` diff removes only `invoke`;
  - after `uv sync --locked`, `uv pip show invoke` fails.
- [x] 3.3 Extend `test_wheel_metadata`: add `invoke` to the forbidden list, assert that `Requires-Dist` is exactly click plus pyjwt[crypto], and add `tasks.py` to the legacy names. Verify with `uv run pytest -m packaging`.
- [x] 3.4 Verify that the legacy-reference scan (`poetry|flake8|LINT_CFG|\binvoke\b`, excluding the archive, the lockfile and this change) finds only Click's `invoke_without_command`/`ctx.invoke`. Then commit.

## 4. Mechanical Ruff fixes (commit: `style: resolve repository-wide Ruff findings`)

- [x] 4.1 Apply the safe `ruff check --fix` fixes and `ruff format`, wrap the E501 line, and switch to modern annotations: `TextIO | None` for the file object, `dict[str, Any]` and `datetime.UTC`. Verify the following:
  - only the 2 BLE001 findings remain;
  - `ruff format --check .` passes;
  - all JWT tests pass unchanged;
  - the `jwt_util.py` diff touches only imports, annotations, `UTC` and layout.

  Then commit.

## 5. JWT error sanitisation (commit: `fix: sanitise JWT errors and preserve expected CLI behaviour`)

- [x] 5.1 Write the new tests first and confirm they FAIL against the commit-4 code:
  - exact fixed messages for every category in design.md §7;
  - sentinel tests: sentinel values in the URL password, the query and a scheme-less `--jwks`;
  - mocked `PyJWKClientConnectionError`, `URLError`, `HTTPError`, `OSError`, `PyJWKClientError`, `PyJWKSetError`, `InvalidKeyError`, `ExpiredSignatureError`, `InvalidAudienceError`, `InvalidIssuerError`, `DecodeError` and `JSONDecodeError` whose messages contain a sentinel;
  - a JWKS whose invalid keys contain a sentinel;
  - all asserting the sentinel is absent from stdout and stderr, with exit 1;
  - a `RuntimeError(sentinel)` injected into `decode_no_verify`, which must report only `RuntimeError` plus the debug hint, exit 1, and no sentinel;
  - `JWT_DECODE_DEBUG=1`, which re-raises the injected error and shows a traceback for a malformed token;
  - direct calls to `decode_no_verify`/`format_timestamp_fields` propagating unexpected errors.
- [x] 5.2 Narrow the timestamp handler to `(TypeError, ValueError, OverflowError, OSError)`. Verify that the timestamp tests pass.
- [x] 5.3 Implement `JwtDecodeError`, phase-scoped input and JWKS handling, `_describe_jwt_error` and the CLI boundary handler with `JWT_DECODE_DEBUG`, as in design.md §7. Probe whether `cryptography` raises a bare `ValueError` for bad key material; if it does, map it and test it. Verify the following:
  - all JWT tests pass;
  - `uv run ruff check .` reports 0 findings with no `noqa`;
  - no `except Exception` exists outside the documented CLI boundary;
  - `rg 'str\(exc|\{exc\}|\{e\}' src/jwt_util.py` is empty.
- [x] 5.4 Verify that the whole default suite passes, then commit.

## 6. Static type checking (commit: `chore: enforce static type checking across source and tests`)

- [x] 6.1 Run `uv add --dev "mypy>=2.5,<2.6"` and add the `[tool.mypy]` config and override from design.md §8. Verify the following:
  - the `uv.lock` diff only adds packages;
  - `uv lock --check` passes;
  - `uv run mypy src tests` reports the known src/test findings (minus `jwt_util.py` findings already fixed in group 4) and nothing unexpected.
- [x] 6.2 Fix `src`:
  - in `pull.py`, add a `_skip() -> NoReturn` helper and use explicit `None` guards with unchanged order and messages;
  - annotate the two `cli.py` files (with a ParamSpec for `guarded`) and `discovery.py`.

  Verify that `uv run pytest -q tests/test_repo_pull.py tests/test_repo_cli.py tests/test_apply.py` passes unchanged.
- [x] 6.3 Fix the 23 test findings as in design.md §8: `dataclasses.replace` in `test_policy.py`, a `uv` fixture, typed recorder functions, fixture parameter annotations and the corrected return type. Verify all of the following:
  - `uv run mypy src tests` exits 0;
  - `rg 'type: ignore' src tests` shows only error-coded ignores;
  - there is no new `cast(`;
  - the default suite passes with an unchanged count;
  - deliberately adding an unannotated function under `src/` makes mypy report `no-untyped-def` (revert afterwards).

  Then commit.

## 7. Packaging metadata and sdist (commit: `build: improve package metadata and source distribution`)

- [ ] 7.1 Add `description`, `readme`, `keywords`, `classifiers` and `[project.urls]` as in design.md §9. Verify with `git diff pyproject.toml` that name, version, licence, `requires-python`, scripts and discovery are unchanged.
- [ ] 7.2 Add `MANIFEST.in` (graft tests, include uv.lock, the exclusions). Verify two things:
  - an sdist built from a clean `git archive` copy contains every tracked `tests/*.py` and `uv.lock`;
  - an sdist built from a copy polluted with `__pycache__`, `.pyc`, cache directories, `.DS_Store` and `*~` files contains none of them, nor `.envrc`, `.idea`, `openspec` or `src/cli`.
- [ ] 7.3 Extend `tests/test_packaging.py` with assertions for:
  - metadata fields (summary, markdown readme, URLs, keywords, classifiers, no `License ::`, no other Python minor version);
  - sdist completeness and exclusions;
  - a rebuilt-from-sdist wheel with an equal file list, entry points and METADATA.

  Verify that `uv run pytest -m packaging` passes.
- [ ] 7.4 Check that the sdist works on its own:
  - extract it into a temporary directory outside any Git repository;
  - run `UV_PROJECT_ENVIRONMENT=<tmp> uv sync --locked`;
  - run `uv run --frozen pytest -q` and confirm it exits 0 with no failures or skips;
  - install the wheel rebuilt from the sdist into a fresh temporary virtual environment and confirm that all three commands' `--help` exit 0 from outside any checkout.

  Then commit.

## 8. Documentation (commit: `docs: document the development and verification workflow`)

- [ ] 8.1 Tighten `organizer_section()` in `tests/test_repo_docs.py` so it ends at the next `## ` heading.
- [ ] 8.2 JWT section of the README:
  - add the exit-status table (0, 1, 2);
  - recommend stdin/`--file` for sensitive tokens;
  - document `JWT_DECODE_DEBUG=1` with its sensitivity warning;
  - fix "installs both".

  Verify that the rest of the end-user text is unchanged.
- [ ] 8.3 Add `## Development` at the end of the README. Include every command from the developer-tooling spec, with `uv run ruff format .` listed separately and the offline checks clearly separated from commands that may download. Verify that `uv run pytest -q tests/test_repo_docs.py` passes. Then commit.

## 9. Final verification and push

- [ ] 9.1 Run every quality gate and verify each exits 0: `uv lock --check`, `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src tests`, `uv run pytest -q`, `uv run pytest -m packaging`, `uv build` (output outside the checkout), `openspec validate --all --strict`, `git diff --check`.
- [ ] 9.2 Run the offline gates in the `sandbox-exec` network-deny profile: `uv run --frozen ruff check .`, `ruff format --check .`, `mypy src tests` and `pytest -q`. Verify each exits 0, with the same pass count as 9.1.
- [ ] 9.3 Clean copy: from `git archive HEAD`, run `uv sync --locked` (temporary environment) and `uv build`. Verify that the wheel's METADATA has no `invoke`, and that the wheel installs into a fresh temporary virtual environment where `jwt-decode` (help and decode), `git-branch-cleanup` (help and a disposable-repo preview) and `repo` (`--root <tmp> ls`) all work from outside the checkout.
- [ ] 9.4 Verify that the branch-cleanup and organizer test files pass with the same counts as the baseline, and that `uv tool list` / `which` output for the three commands is unchanged.
- [ ] 9.5 Review `git log` and `git status`, push with `git push -u origin chore/modernise-tooling` (no force), and verify that `git ls-remote origin chore/modernise-tooling` equals the local HEAD.

## Workflow follow-up

- The user reviews the implementation, then a PR is opened (not part of this apply run).
- Separate change for JWT hardening: design.md Risks, security findings 1–6.
- Archive this change after merge.
