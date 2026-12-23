# Design: Modernise developer tooling and resolve technical debt

## Context

See proposal.md for motivation. All figures below were measured on branch `chore/modernise-tooling` at `27899fd`, which equals `main`, with a clean working tree, on macOS (Darwin 27.3, arm64), CPython 3.13.7, uv 0.14.0, Ruff 0.17.8 and pytest 9.2.0. Measurements were read-only.

### 1. Measured baseline

**Ruff lint** (`ruff check .`, existing config): **20 findings**, matching the expected baseline. 15 are auto-fixable.

| File | Rule | Count | Nature |
|---|---|---|---|
| `src/jwt_util.py` | UP045 `Optional[X]` → `X \| None` | 8 | mechanical |
| `src/jwt_util.py` | UP006 `List`/`Tuple` → `list`/`tuple` | 4 | mechanical |
| `src/jwt_util.py` | UP035 deprecated `typing.List`/`Tuple` import | 2 | mechanical |
| `src/jwt_util.py` | BLE001 blind `except Exception` (lines 27, 151) | 2 | **behavioural** |
| `src/jwt_util.py` | UP017 `timezone.utc` → `datetime.UTC` | 1 | mechanical |
| `src/jwt_util.py` | I001 unsorted imports | 1 | mechanical |
| `src/jwt_util.py` | E501 line 83 (91 > 88) | 1 | mechanical |
| `src/cli/tasks.py` | F541 f-string without placeholders | 1 | resolved by deletion |

**Ruff format**: 2 files would be reformatted (`src/jwt_util.py`, `src/cli/tasks.py`) and 53 are already formatted. The config is `pyproject.toml` only: no parent or user-level Ruff config, `line-length` 88 by default, no exclusions, no per-file ignores.

**mypy**: not installed in the project. The baseline was taken with mypy 2.5.0 run ephemerally through `uvx` against the project interpreter, with its cache in `/tmp`. The project environment was not modified.

| Target | mypy defaults | Proposed config |
|---|---|---|
| `src` (20 files) | 7 errors / 2 files | **15 errors / 6 files** (13 excluding `src/cli/tasks.py`) |
| `tests` (21 files) | 27 errors / 17 files | 320 errors / 20 files |

The `src` findings under the proposed config:

- `repo_organizer/pull.py`, 6 findings (`union-attr`, `index`, 4× `arg-type`). These are narrowing gaps, not bugs. `_require(cond, reason)` raises `Skip`, but mypy cannot see that it narrows `st.remote_head`, `st.branch`, `st.oid` and `st.upstream_ref`.
- `git_branch_cleanup/cli.py`, 3 findings: `_collect` and the `collect` parameter of `_delete` are unannotated, which produces a `no-any-return` from `collect()`.
- `repo_organizer/cli.py`, 1 finding: the inner `wrapper` of `guarded` is unannotated.
- `repo_organizer/discovery.py`, 1 finding: `_record(found, …)` is unannotated.
- `jwt_util.py`, 2 findings: `token_file: Optional[click.File]` is wrong because `click.File` is the parameter type, not the value type. This gives `attr-defined` on `.read()` and `no-any-return`.
- `cli/tasks.py`, 2 findings (`no-untyped-def`), removed with the file.

Tests break down as 282 `no-untyped-def` (unannotated test functions and fixtures), 23 `import-untyped` and 15 assorted. The `import-untyped` findings arise only when `tests` is checked alone: mypy then resolves the editable install, which has no `py.typed` marker. No third-party stubs are needed: `click` and `jwt` ship `py.typed`, and cryptography is inline-typed.

**Approved configuration baseline** (`mypy src tests` together; stronger rules for `src` modules, untyped test functions allowed, bodies checked; mypy 2.5.0): **36 findings: 13 in `src`, 23 in `tests` across 10 files.**

| Test file | Findings | Nature |
|---|---|---|
| `test_policy.py` | 8× `arg-type` (line 57), 1× `operator` (line 234) | `**dict[str, object]` defaults passed to `RepoState`; an `in` check on `str \| None` |
| `test_packaging.py` | 3× `no-any-return`, 2× `list-item`, 1× `union-attr` | untyped fixture parameters; `shutil.which()` result used as `str`; `extractfile()` returning `IO[bytes] \| None` |
| `test_apply.py`, `test_refresh.py` | 3× `func-returns-value` | `calls.append(x) or real(...)` lambdas |
| `conftest.py`, `test_repo_clone.py`, `test_repo_config.py` | 3× `no-any-return` | untyped fixture parameters returning `Any` |
| `test_repo_status.py` | 1× `return-value` | helper declares `tuple[str, str, str]` but builds `tuple[str, ...]` |
| `test_repo_docs.py` | 1× `arg-type` | `shutil.which()` result in an argv list |

**Tests**: 314 collected. Default run: **309 passed, 5 deselected (packaging), 0 skipped, 0 failed** in about 75 s. With outbound network denied (macOS `sandbox-exec` profile `deny network-outbound (remote ip)`), the result is again 309 passed. Collection also passes under `pytest --strict` and `-W error`. The packaging tests were not executed during planning, because they need uv's build environment. A manual build of wheel and sdist from a `git archive` copy in `/tmp` succeeded, and a wheel rebuilt from the sdist had an identical file list.

**Behavioural coverage**: `git-branch-cleanup` and `repo` have extensive tests: CLI, policy, Git, discovery, clone, pull, status, docs and packaging. `jwt-decode` has **one** assertion path, the packaging smoke test: `--help`, plus decoding one unsigned token, checking only `=== Header ===` and `"sub": "test"`. Input precedence, stdin, file input, timestamp rendering, `--raw`, verification and every error path are untested.

**Dependencies**: three direct runtime dependencies (`invoke>=1.7.1`, `pyjwt[crypto]>=2.10.1`, `click>=8.1`) and two dev dependencies (`pytest>=8`, `ruff>=0.17,<0.18`). `uv.lock` resolves 14 packages including the project, and `uv lock --check` passes. `invoke` 2.2.1 has no dependencies of its own.

**Other findings**:

- `src/cli/` has never been packaged since #4/#5. The explicit `packages`/`py-modules` lists exclude it, and no console script, import, test or document refers to it. It runs `poetry run flake8`/`mypy … scripts src` against a Poetry setup that was removed (no `poetry.lock`, no `[tool.poetry]`, no `scripts/` directory). Its only effect today is that `invoke` installs `inv`/`invoke` into the project `.venv`, and into the hidden environments of `uv tool`/`pipx` installs.
- The sdist includes `tests/test_*.py` through setuptools' default pattern, but **not** `conftest.py`, `helpers.py` or `organizer_support.py`. The shipped tests are therefore unrunnable.
- Wheel `METADATA` has no `Summary`, no long description, no `Project-URL`, no keywords and no classifiers.
- `[build-system] requires` lists `wheel`. That is unnecessary since setuptools 70.1, but harmless.
- `jwt_util.py`:
  - A `--jwks` URL containing userinfo (`https://user:secret@host/…`) fails with `Error: nonnumeric port: 'secret@host'`, which **prints the password**.
  - `--jwks notaurl` prints `Error: unknown url type: 'notaurl'`, echoing the URL.
- README:
  - "installs both `jwt-decode` and `git-branch-cleanup`" is stale, since there are three commands.
  - `jwt-decode`'s exit statuses are undocumented.
  - There is no development section.
- `.gitignore` already covers `.venv`, `.pytest_cache/`, `.mypy_cache/`, `__pycache__/`, `*.egg-info/`, `build/`, `dist/` and `.idea/`. `.ruff_cache/` writes its own `.gitignore`. No change is needed.
- `.envrc` contains only `layout uv`. It was read, not executed, and is kept.

- PyJWT exception messages are not safe to print verbatim. `InvalidKeyError` and `PyJWKError` embed the full JWK data (`kty is not found: {jwk_data}`). `PyJWKClientError` embeds the attacker-controlled `kid`. `PyJWKClientConnectionError` embeds urllib's error text.

### Constraints

The source layout (`src/{git_branch_cleanup,git_common,repo_organizer}/`, `src/jwt_util.py`) is preserved. JWT code stays independent of Git code. No new runtime dependency is added.

## Goals / Non-Goals

**Goals:**

- Every gate in the developer-tooling spec passes, and the default gates also pass offline.
- JWT behaviour is pinned by tests *before* `jwt_util.py` is touched. The intended observable differences are limited to these:
  - expected failures print fixed, sanitised messages (the exit statuses are unchanged);
  - unexpected errors print only their type name unless `JWT_DECODE_DEBUG=1` is set.
- mypy covers `src` and `tests` in one gate.
- The sdist is complete and self-sufficient.

**Non-Goals:**

- Changing the JWKS URL scheme policy, algorithm allow-list, audience or issuer rules, or leeway.
- Moving `jwt_util.py` into a package, or sharing code with `git_common`. That includes `git_common.redact`, because JWT stays independent of Git code.
- CI, pre-commit, coverage thresholds, version bump, tags or publishing.

## Decisions

### 2. Legacy task retirement

Delete `src/cli/tasks.py` and `src/cli/__init__.py`. The directory disappears with them, because Git does not track directories. Evidence that nothing needs them:

- they are excluded from `[tool.setuptools] packages`;
- no `project.scripts` entry points at them;
- no import of `cli.tasks` or `from cli` exists;
- no test, README section or spec refers to them, apart from the wheel test asserting their *absence*;
- they invoke tools that are absent from the project.

Archived OpenSpec documents stay untouched.

*Rejected alternatives*:
- A `Makefile`, `nox` or `just` file: another layer for six short `uv` commands.
- Keeping the files "for reference": Git history already preserves them.

### 3. Runtime dependency reduction

Run `uv remove invoke`. The result is exactly `click>=8.1` and `pyjwt[crypto]>=2.10.1`:

- `click` is imported by all three commands;
- `jwt` is imported by `jwt_util`;
- the `crypto` extra provides `cryptography` for RS/ES/PS verification.

An import scan of `src/` against `sys.stdlib_module_names` finds only `click`, `jwt` and `invoke` as non-standard-library imports, and `invoke` comes solely from `src/cli/tasks.py`.

Expected lock change:

- **Removed**: `invoke`, which has no transitive dependencies.
- **Added** to the dev group: `mypy` plus its dependencies (`mypy-extensions`, `pathspec`, `typing-extensions`, `librt`, `ast-serialize`).
- **Unchanged**: all existing pins. Never run `uv lock --upgrade`. Verify by diffing `uv.lock`.

### 4. Dependency group management

Run `uv add --dev "mypy>=2.5,<2.6"`, mirroring the Ruff policy of a bounded minor range. `pytest>=8` stays, because `--strict-markers`/`--strict-config` exist in pytest 8 and 9. No stub packages are added. If a third-party `import-untyped` ever appears, use a justified per-module override, never a global `ignore_missing_imports`.

### 5. Repository-wide Ruff enforcement

The config is unchanged: `select = ["E","F","I","UP","B","BLE"]`, `target-version = "py313"`, default line length, no exclusions, no per-file ignores, no `noqa`. The changes land in two commits:

1. **Mechanical**: safe fixes, `ruff format`, a manual E501 wrap, annotations and `datetime.UTC`. The JWT tests pass unchanged before and after.
2. **Behavioural**: the two BLE001 sites, as described in §7.

`datetime.UTC` is an alias of `timezone.utc`, so `isoformat()` output is identical. The timestamp tests pin it.

### 6. JWT behavioural compatibility

`tests/test_jwt_decode.py` is committed first, passing against the **current** code. Error-path tests in that commit assert only stable properties: exit status, a single `Error:` line, an empty stdout and the absence of the token. Message-specific, sanitisation and debug tests arrive with the fix, and are first confirmed to fail against the old code. That way every commit on the branch is green.

Conventions:

- `CliRunner` with separate stdout/stderr capture.
- Tokens built with `jwt.encode`: `alg=none` for inspection, RS256 for verification.
- An RSA-2048 key pair generated in memory once per module, never written to disk.
- JWKS retrieval simulated by patching `PyJWKClient.fetch_data` or `urllib.request.urlopen`.
- Only `.invalid` hosts.
- Expiry computed from `time.time()` with a ±10 minute offset.
- The whole test module is fully annotated.

Preserved behaviour, pinned explicitly:

- input precedence: positional, then `--file`, then non-tty stdin;
- a whitespace-only positional token is not treated as missing (exit 1);
- timestamp fallback rules, including the `true`/`1.9` → epoch 1 quirk;
- `print`-based output;
- help text and option names.

Out-of-range timestamp tests assert the fallback, never which exception type triggered it.

### 7. Exception handling and error sanitisation

**Principle.** Error text shown to the user is always a fixed string chosen by exception *type* (and, for audience errors, by whether `--aud` was given). It is never built from a third-party exception message, URL, token, response body or header. Application functions do not catch what they do not expect.

**Timestamp conversion.** `except (TypeError, ValueError, OverflowError, OSError)`:

| Exception | Example source |
|---|---|
| `TypeError` | `int(None)` or `int([…])` |
| `ValueError` | `int("abc")`, `int("1.5")`, or year out of range |
| `OverflowError` | `int(inf)` or a value beyond `time_t` |
| `OSError` | platform `gmtime` limits |

**Error type.** `JwtDecodeError(click.ClickException)` with `exit_code = 1`. Click prints `Error: <message>` to stderr and exits 1, the same shape as today. It is always raised `from` the original exception, so `__cause__` is preserved for debug mode. Click never prints the cause chain.

**Phase-scoped mapping.** Generic types such as `ValueError` and `OSError` mean different things in different phases, so each phase maps only the exceptions it can produce:

| Phase | Exception | Message |
|---|---|---|
| Input (`_read_token_from_inputs`) | `UnicodeDecodeError` | `Token input is not valid UTF-8 text` |
| Input | `OSError` | `Could not read the token input` |
| JWKS URL check (before any I/O, by constructing the `urllib.request.Request` that PyJWKClient would build) | `ValueError` | `Invalid --jwks URL` |
| JWKS retrieval (`PyJWKClient.get_signing_key_from_jwt`) | `http.client.InvalidURL` | `Invalid --jwks URL` |
| JWKS retrieval | `json.JSONDecodeError`, `UnicodeDecodeError` | `The JWKS response is not valid JSON` |
| JWKS retrieval | `OSError` (unwrapped socket/HTTP errors) | `Could not retrieve the JWKS from the --jwks URL (…)` |
| JWKS retrieval | `http.client.HTTPException` other than `InvalidURL` (e.g. truncated response) | `Could not retrieve the JWKS from the --jwks URL (…)` |
| JWKS retrieval | `ValueError`, `TypeError`, `AttributeError` raised by PyJWT/`cryptography` while loading malformed keys (probed: RSA numbers out of range → `ValueError`; non-string `n` → `TypeError`; `keys` containing strings → `AttributeError`) | `The JWKS response does not contain a usable key set` |
| Any PyJWT call | `jwt.PyJWTError`, mapped by `_describe_jwt_error` | see below |

`_describe_jwt_error` checks the most specific subclasses first:

| PyJWT exception | Message |
|---|---|
| `PyJWKClientConnectionError` | `Could not retrieve the JWKS from the --jwks URL (connection failed, timed out or returned an HTTP error)` |
| `PyJWKClientError` | `No signing key in the JWKS matches the token's key ID (kid)` |
| `PyJWKSetError`, `PyJWKError`, `InvalidKeyError` | `The JWKS response does not contain a usable key set` |
| `ExpiredSignatureError` | `Signature has expired` (the same text as before) |
| `ImmatureSignatureError` | `The token is not yet valid (nbf or iat is in the future)` |
| `InvalidAudienceError` | `Invalid audience: the token has an audience (aud) claim; pass the expected value with --aud` when `--aud` is absent; otherwise `Invalid audience: the token's audience does not match --aud` |
| `InvalidIssuerError` | `Invalid issuer: the token's issuer does not match --iss` |
| `MissingRequiredClaimError` | `The token is missing the required '<claim>' claim`, where `claim` is printed only if it is one of `aud`, `iss`, `exp`, `nbf`, `iat`, `sub` or `jti`; otherwise `…a required claim` |
| `InvalidSignatureError` | `Signature verification failed` |
| `InvalidAlgorithmError` | `The token's algorithm is not allowed for JWKS verification` |
| `InvalidIssuedAtError` | `The token's issued-at (iat) claim is invalid` |
| `DecodeError` | `Malformed token: expected three base64url-encoded segments with a JSON header and payload` |
| other `InvalidTokenError` | `Invalid token` |
| other `PyJWTError` | `The token could not be decoded or verified` |

Your review list maps onto this design as follows:

- `PyJWTError` and `PyJWKClientConnectionError` are mapped by type and never echoed.
- `OSError`, `UnicodeDecodeError`, `InvalidURL`, `ValueError` and `JSONDecodeError` are each caught only in the phase where they are an expected failure.
- `ValueError` is never caught globally.
- The retrieval-phase catch of `ValueError`/`TypeError`/`AttributeError` wraps one library call that parses untrusted data. None of our own code runs inside it, so it cannot mask a defect in this project.
- A scheme-less `--jwks` such as `user:pw@host/keys` is parsed by urllib as the unsupported scheme `user`, and fails when opened. It is therefore reported as a retrieval failure, still without echoing the URL. Classifying it as an invalid URL would need scheme validation, which is excluded scheme policy.

**CLI boundary** (`cli()` only):

```python
except (click.ClickException, click.exceptions.Exit, click.Abort):
    if debug and isinstance(exc, JwtDecodeError): print the traceback of exc
    raise
except Exception as exc:
    if debug: raise
    raise JwtDecodeError(f"Unexpected internal error ({type(exc).__name__}). Set JWT_DECODE_DEBUG=1 …") from None
```

`from None` suppresses the context chain. Only the type name is printed, and that comes from code, not from data. Ruff's BLE001 accepts this handler because it re-raises. `KeyboardInterrupt` is not an `Exception`, so Click's normal `Aborted!` handling applies as before.

`JWT_DECODE_DEBUG=1` is read from the environment on each run. Debug output may include sensitive data, and the README says so. We do **not** claim that Python tracebacks can never disclose secrets: that is exactly why they are off by default.

*Rejected alternatives*:

- Echoing PyJWT messages: they can carry JWK content and `kid` values.
- Regex redaction: fragile and incomplete.
- A global `except ValueError`: it would mislabel programming errors.
- A `--debug` option: it changes the CLI surface, whereas an environment variable does not.
- Unconditional tracebacks for unexpected errors: they risk disclosure at the public boundary.

### 8. Static typing adoption

```toml
[tool.mypy]
python_version = "3.13"
warn_unused_configs = true
warn_return_any = true
warn_unused_ignores = true
warn_redundant_casts = true
no_implicit_optional = true
check_untyped_defs = true
show_error_codes = true
pretty = true

[[tool.mypy.overrides]]
module = ["jwt_util", "git_branch_cleanup.*", "git_common.*", "repo_organizer.*"]
disallow_untyped_defs = true
disallow_incomplete_defs = true
```

The gate is `uv run mypy src tests`. The override **strengthens** the rules for application modules. Test modules use the base settings: unannotated test functions and fixtures are allowed (pytest injects their arguments), and bodies are still checked through `check_untyped_defs`. There is no `exclude` and no `ignore_missing_imports`. `strict = true` is not used, because it forces generics and call annotations with no defect-finding value here.

**`src` fixes (13).** None changes runtime behaviour.

- `pull.py`: add `def _skip(reason: str) -> NoReturn: raise Skip(reason)`. `_require` becomes `if not cond: _skip(reason)`. The four `None` guards become `if st.branch is None: _skip("detached HEAD")` and so on, which lets mypy narrow through `NoReturn`. Check order and messages are unchanged. `typing.NoReturn` is chosen over `Never` because it documents a function that never returns.
- `git_branch_cleanup/cli.py`: annotate `_collect`; `_delete(collect: Callable[[], core.RepoState])`.
- `repo_organizer/cli.py`: `def guarded[**P](func: Callable[P, int | None]) -> Callable[P, NoReturn]`. The wrapper always calls `sys.exit`.
- `discovery.py`: `found: dict[str, tuple[bool, tuple[str, ...]]]`.
- `jwt_util.py`: `token_file: TextIO | None`, `dict[str, Any]` for JSON objects, `issuer: list[str] | None`.

**`tests` fixes (23).**

- `test_policy.py`:
  - build the default `RepoState` directly and apply overrides with `dataclasses.replace(state, **kw)`, rather than passing `**dict[str, object]`;
  - narrow `result` with `assert result is not None` before `in`. That assertion already holds in that branch.
- `test_packaging.py`:
  - annotate fixture parameters (`tmp_path_factory: pytest.TempPathFactory`, `wheel: Path`);
  - a `uv` fixture returns `str` and skips when uv is missing, replacing the module-level `str | None`;
  - check `extractfile()` for `None` with an assertion message.
- `test_apply.py`, `test_refresh.py`: replace the `append(...) or True` lambdas with small typed recorder functions.
- `conftest.py`, `test_repo_clone.py`, `test_repo_config.py`: annotate the fixture parameters whose `Any` leaks into a declared return type.
- `test_repo_status.py`: declare the helper's return as `dict[str, tuple[str, ...]]`, which is what it builds.
- `test_repo_docs.py`: carry the shell path as `str` from the already-filtered `SHELLS` list instead of calling `shutil.which` again.

There is no `cast`, no new `Any` beyond JSON payloads and the dataclass-replace keyword map, no fake fallback values, and no new `type: ignore`. The existing error-coded `# type: ignore[union-attr]` in `git_branch_cleanup/cli.py` stays only if `warn_unused_ignores` confirms it is still needed.

*Rejected alternatives*:

- Pyright: excluded.
- Annotating every test function: 282 annotations with no defect value; the override is narrowly about signatures.
- Excluding tests: rejected.

### 9. Packaging improvements

`[project]` gains:

- `description`: the approved sentence;
- `readme = "README.md"`;
- `keywords = ["git", "cli", "jwt", "jwks", "branch-cleanup", "repository"]`;
- `classifiers = ["Environment :: Console", "Intended Audience :: Developers", "Programming Language :: Python :: 3", "Programming Language :: Python :: 3 :: Only", "Programming Language :: Python :: 3.13", "Topic :: Software Development :: Version Control :: Git", "Topic :: Utilities"]`;
- `[project.urls]` `Repository`/`Issues` on `https://github.com/codespider/dev-utils`.

There are no OS, development-status or licence classifiers, and no untested Python versions. Discovery stays explicit. The `wheel` build requirement stays, because removing it is unrelated.

**sdist `MANIFEST.in`:**

```
graft tests
include uv.lock
global-exclude *.py[cod] *~ .DS_Store
prune tests/__pycache__
```

- `uv.lock` is included so that `uv sync --locked` works inside the extracted sdist, the same way it does in the checkout.
- Test files reference only `CHECKOUT = Path(__file__).parents[1]`, which resolves to the extracted directory. `README.md` and `LICENSE` are present there. Nothing calls Git on the checkout itself, because `guard()` refuses it.
- Verification:
  - build from a clean `git archive` copy, *and* from a copy deliberately polluted with caches and bytecode;
  - extract into a temporary directory outside any repository;
  - `uv sync --locked` with `UV_PROJECT_ENVIRONMENT` in a temporary path;
  - `uv run --frozen pytest -q` passes;
  - rebuild the wheel, compare its file list, entry points and METADATA, and install it into a fresh environment and run all three commands.

The packaging tests gain assertions for exact `Requires-Dist` and for `invoke`/`mypy`/`tasks.py` absence. They also cover the metadata fields, sdist completeness and exclusions, and the rebuilt wheel's equality. The full "run tests from the sdist" check stays a manual verification step, because nesting a full pytest run inside a packaging test would double the runtime.

### 10. Test isolation

The existing isolation is unchanged: autouse `isolated_git`, `guard()`, local bare remotes with `insteadOf`, and `--norc`/`-f` shells. Additions:

- `--strict-markers --strict-config`;
- `.invalid` hosts and patched JWKS fetches;
- offline verification as a documented manual gate (`sandbox-exec` on macOS).

A Python-level socket guard was rejected because Git subprocesses bypass it, and the request rules out plugins.

### 11. Documentation

These go in `README.md` only; no CONTRIBUTING.md.

- **JWT section**: an **Exit status** table (0, 1, 2); a recommendation to pass sensitive tokens through stdin or `--file` rather than as an argument, because arguments are visible in shell history and process listings; and `JWT_DECODE_DEBUG=1`, with its sensitivity warning.
- Fix "installs both".
- **`## Development`** at the end of the README:
  - Python ≥3.13;
  - `uv sync --locked`;
  - runtime versus dev dependencies;
  - **offline checks** after sync: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src tests`, `uv run pytest -q`;
  - **commands that may download dependencies**: `uv sync --locked`, `uv lock`, `uv run pytest -m packaging`, `uv build`;
  - the formatter `uv run ruff format .`, listed separately.
- `test_repo_docs.organizer_section()` is tightened to stop at the next `## ` heading.

### 12. Migration and rollback

There is no data migration. Run `uv sync --locked` after pulling, which removes `invoke` from `.venv`. Installed tools can be refreshed with `uv tool install --force .`, at the user's discretion; this change does not touch installed tools.

Rollback: each logical step is a separate commit, so it can be reverted individually or as a branch. `pyproject.toml` and `uv.lock` change together. Nothing is published, tagged or installed globally.

## Risks / Trade-offs

- **[Risk] An unanticipated expected error now reports "Unexpected internal error (Type)".** → The mapping was derived from PyJWT 2.10.1 sources and live probes, and each category has a test. The type name and `JWT_DECODE_DEBUG=1` make diagnosis quick.
- **[Risk] Scripts that parsed old error text.** → The `Error:` prefix and exit codes are unchanged. Old texts that were fixed (`Signature has expired`) are kept, and the others leaked data.
- **[Risk] Re-locking moves pins.** → Only `uv remove`/`uv add`; review the `uv.lock` diff.
- **[Risk] mypy upgrades.** → Bounded at `<2.6`.
- **[Risk] Debug mode discloses secrets.** → It is opt-in, documented as sensitive, and off by default.
- **[Risk] Platform claims.** → Verified on macOS arm64 only; Linux is not claimed.
- **[Trade-off] Test functions stay unannotated.** → Their bodies are still checked, and new test code is annotated.
- **[Trade-off] No in-suite network blocker.** → Process-level sandbox verification instead.

**Security findings for a separately scoped JWT hardening change:**

1. `--jwks` accepts `http://` and `file://` (urllib behaviour). This allows key substitution on-path and local file reads.
2. Inspection output has no "signature NOT verified" marker.
3. `--jwks`, `--aud` and `--iss` are silently ignored without `--verify`.
4. Boolean and float timestamp claims render as epoch dates.
5. No explicit JWKS fetch timeout is configured (PyJWKClient's default applies), and responses have no size limit.
6. Tokens passed as positional arguments are visible to other local users through process listings. This change only documents the issue.

## Approved Decisions

The following were approved in review: complete tests and `uv.lock` in the sdist; fixed sanitised JWT messages; `mypy src tests` with stronger `src` rules; `mypy>=2.5,<2.6`; no OS or development-status classifiers; a README Development section.
