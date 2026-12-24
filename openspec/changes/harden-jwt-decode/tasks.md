# Tasks

Work on `feat/jwt-hardening`. Follow test-first order: in each group, write or adjust the tests, confirm they fail for the expected reason, implement, then confirm they pass. Every group must leave `uv run pytest -q` green and is committed on its own.

Constraints:
- Never run an unrestricted `uv lock --upgrade` or edit `uv.lock` by hand.
- Never contact real endpoints. Hosts are `.invalid`, `192.0.2.x` or `2001:db8::`; keys are generated in memory; no `PRIVATE KEY` text is committed.
- No temporary `skip`, `skipif`, `xfail`, weakened assertions or disabled security tests in any commit.
- Do not hard-code total test counts.
- Do not modify the Git utilities (`git_branch_cleanup`, `git_common`, `repo_organizer`) or their tests.
- Commits use conventional commit messages with no `Co-Authored-By` or other Claude attribution trailers. The owner has authorised committing each group and pushing `feat/jwt-hardening` after group 10. Do not merge, open a pull request or archive this change.

Design references are to `design.md` sections (§) and decisions (D-n). Requirement names refer to `specs/jwt-decoding/spec.md`.

## 0. Prerequisites

- [x] 0.1 The completed `modernise-tooling` archive and its specification sync are committed separately, before any Phase 3.5 change (`0f9fef3 chore(openspec): archive modernise-tooling change`).
- [x] 0.2 The planning artifacts reflect the owner decisions of 2026-12-24 and `openspec validate --all --strict` passes. Commit them as `docs(openspec): propose harden-jwt-decode change`.

## 1. Baseline, network guard and transport fake

- [x] 1.1 Record the baseline on HEAD:
  - `uv lock --check`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src tests`, `uv run pytest -q` and `uv run pytest -m packaging` all exit 0;
  - note the pass and deselect counts for later comparison, without asserting them in tests;
  - record the pass counts of `tests/test_jwt_decode.py` and of the branch-cleanup and organizer test files (`test_apply`, `test_classification`, `test_cli_options`, `test_discovery`, `test_fixtures`, `test_git`, `test_policy`, `test_refresh`, `test_report`, `test_repo_*`).
  - Recorded at `b401578` (macOS arm64, Python 3.13.7): all gates exit 0; `pytest -q` 461 passed, 9 deselected; `pytest -m packaging` 9 passed; `test_jwt_decode` 152; `test_apply` 24, `test_classification` 13, `test_cli_options` 6, `test_discovery` 22, `test_fixtures` 4, `test_git` 21, `test_policy` 47, `test_refresh` 15, `test_report` 5, `test_repo_cli` 9, `test_repo_clone` 26, `test_repo_config` 12, `test_repo_discovery` 17, `test_repo_docs` 12, `test_repo_pull` 25, `test_repo_status` 12, `test_repo_urls` 39.
- [x] 1.2 Record the intentionally changing tests for the final report (not in code). Each is updated explicitly, never deleted without replacement:
  - `test_help_lists_every_option`: `--verify / --no-verify` becomes two separate flags (D3);
  - `test_header_and_payload_rendering_is_exact`: `stderr == ""` becomes the warning;
  - `test_inspection_ignores_verification_options`: becomes the rejection tests;
  - the `jwks` and `urlopen_calls` fixtures: become the fake HTTPS connection and the socket guard;
  - `test_unavailable_jwks_endpoint`, `test_non_json_jwks_response`, `test_non_json_jwks_message` and `test_unreachable_jwks_url_query_is_not_echoed`: move to the fake connection;
  - `test_invalid_jwks_url_is_not_echoed`: gets new reasons, and `no-scheme-userinfo` becomes a URL error;
  - `test_unknown_key_message`: the unsigned token now gets the algorithm message;
  - `test_malformed_jwks_messages`: a top-level list now gets the key-set message;
  - `test_jwks_retrieval_errors_are_sanitised`: is re-targeted from `PyJWKClient.get_signing_key_from_jwt` to the selection and transport seams;
  - `test_disallowed_algorithm_message`: adds a zero-request assertion.

  Verify the list against `rg -n 'urlopen|PyJWKClient|fetch_data|stderr == ""|--verify / --no-verify' tests/test_jwt_decode.py`.
- [x] 1.3 Add to `tests/test_jwt_decode.py`, without changing application behaviour:
  - an autouse network guard that makes `socket.getaddrinfo`, `socket.gethostbyname`, `socket.create_connection`, `socket.socket.connect` and `socket.socket.connect_ex` record the attempt and raise `OSError`, then asserts at teardown that nothing was recorded (so a caught exception still fails the test);
  - proxy isolation in the same fixture: remove every `*_proxy`/`*_PROXY` environment variable and replace `urllib.request.getproxies` and `urllib.request.proxy_bypass` with their `*_environment` variants, so neither inherited variables nor the macOS system proxy configuration are consulted;
  - a typed `FakeHTTPSConnection(http.client.HTTPSConnection)` whose `connect()` serves canned raw HTTP responses (including a `CONNECT` reply when tunnelling) or raises a configured exception, and which records each connection's host, port, tunnel target, TLS context and server host name, the raw request bytes, and whether its socket was closed (design §12);
  - move the `jwks` fixture and every `urlopen`-mocking test onto the fake connection, so the transport mocks no longer depend on how PyJWT opens URLs.

  Verify that the full suite passes on PyJWT 2.10.1, and that a deliberately un-mocked `urllib.request.urlopen("https://x.invalid")` inside a scratch test, whose exception is caught, still fails at the guard's teardown (then remove the scratch test).

**Acceptance:** the baseline is recorded; the guard, proxy isolation and fake exist and are typed; all gates are green. Commit: `test(jwt): add network guard and fake HTTPS transport`.

## 2. Dependency review and targeted upgrade (D1)

- [x] 2.1 Re-query OSV for `pyjwt` and `cryptography` immediately before upgrading. If a newer patched release or a new advisory has appeared since 2026-12-24, stop and report before choosing versions.
  - Outcome (2026-12-24): OSV lists no advisories for pyjwt 2.15.1, cryptography 51.0.1, cffi 2.0.0/2.1.1 or click 8.3.1; 2.15.1 and 51.0.1 are the latest releases. `GHSA-gvp8-978c-rx2q` has no fixed version but affects only 2.11.0–2.13.0.
- [x] 2.2 Edit `pyproject.toml` to `"pyjwt[crypto]>=2.15.1"` (nothing else), then run `uv lock --upgrade-package pyjwt --upgrade-package cryptography`. Verify that `git diff uv.lock` moves only:
  - pyjwt 2.10.1 → 2.15.1;
  - cryptography 46.0.3 → 51.0.1;
  - a second `cffi` 2.1.1 entry scoped to `python_full_version >= '3.15'`, with the matching `resolution-markers`.

  Any other version change means revert and report. Verify `uv lock --check` and `uv sync --locked`.
- [x] 2.3 Run `uv run pytest -q`. Because group 1 moved the transport mocks onto the fake connection, no test is expected to fail. If a test fails only because a mock depends on PyJWT internals, update that mock in this same commit so it exercises the same behaviour through the fake connection. Any behavioural failure means stop and report. Do not add `skip`/`xfail` markers or weaken assertions.
  - Outcome: no mock needed changing. Three `test_invalid_jwks_url_is_not_echoed` cases exposed a message change caused by PyJWT itself (the `PyJWKClient` constructor now rejects non-http(s) schemes, and `http.client.InvalidURL` is wrapped in `PyJWKClientConnectionError`). The upgrade commit preserves the existing messages with a type-based mapping in `_signing_key`; groups 5 and 7 replace that code.
- [x] 2.4 Verify `uv run mypy src tests`, `uv run pytest -m packaging` (the wheel's `Requires-Dist` is still exactly `click` and `pyjwt[crypto]`) and `uv run python -c "import jwt, cryptography; print(jwt.__version__, cryptography.__version__)"` → `2.15.1 51.0.1`.

**Acceptance:** the lock diff touches only the listed packages, all tests and packaging tests pass, and nothing is skipped or xfailed. Commit: `build(deps): upgrade pyjwt to 2.15.1 and cryptography to 51.0.1`.

## 3. Inspection warning

- [x] 3.1 Tests first (requirement "Inspection warning"):
  - default, `--no-verify`, `--file`, stdin, `--raw` and `--pretty-time` each give `stderr == WARNING + "\n"` with stdout byte-identical to before;
  - update `test_header_and_payload_rendering_is_exact` to expect the warning on stderr;
  - expired and unsigned tokens remain inspectable and warn;
  - malformed tokens, missing input, non-UTF-8 files and `--help`/`-h` produce no warning;
  - the warning contains no `\x1b`.

  Confirm the new assertions fail.
- [x] 3.2 Add a `WARNING_UNVERIFIED` constant and emit it with `click.echo(..., err=True)` after `pretty_print_jwt` in the inspection path only. Verify that the 3.1 tests pass and that `rg -n 'style\(|secho' src/jwt_util.py` is empty.
- [x] 3.3 Extend the installed-wheel smoke test in `tests/test_packaging.py` to assert `decoded.stderr == "WARNING: Signature not verified. Do not trust these claims.\n"`. Verify with `uv run pytest -m packaging`.

**Acceptance:** every successful inspection warns exactly once on stderr, stdout is unchanged, and there is no warning on failure or help. Commit: `feat(jwt): warn that inspected claims are unverified`.

## 4. Verification option validation (D3)

- [x] 4.1 Tests first:
  - `--verify --no-verify` and `--no-verify --verify`, with and without `--jwks`/`--aud`/`--iss`: exit 2, empty stdout, stderr naming both flags, input not read, no network;
  - default inspection and explicit `--no-verify` still inspect;
  - `--help` lists `--verify` and `--no-verify` (update `test_help_lists_every_option`);
  - `--aud`, `--iss` and `--jwks` without `--verify`, each alone, combined, and with explicit `--no-verify`: exit 2, empty stdout, stderr naming the option(s) and `--verify`;
  - blank or whitespace-only `--aud`, `--iss` (including one blank among several) and `--jwks` with `--verify`: exit 2, naming the option;
  - sentinel option values never appear in the output;
  - stdin given as an object that records `read()` calls is not read on these usage errors;
  - `--verify` without `--jwks` keeps its message;
  - several `--iss` still work, and an issuer prefix does not match.

  Replace `test_inspection_ignores_verification_options` with these tests.
- [x] 4.2 Replace the combined `--verify/--no-verify` option with two independent `is_flag` options. Implement the shared non-blank callback and checks 0–2 of design §5 at the start of the command body, before `_read_token_from_inputs`. No `sys.argv` access. Verify the 4.1 tests and that the help text for `--jwks/--aud/--iss` says "requires --verify".

**Acceptance:** contradictory flags and ineffective options are usage errors (exit 2) raised before input, decoding or network access; default and explicit inspection are unchanged. Commit: `feat(jwt)!: reject conflicting and verification-only options without --verify`.

## 5. JWKS URL validation (D2)

- [x] 5.1 Tests first (requirement "JWKS URL policy"), parametrised.
  - Accepted (validation passes and the fake receives exactly that host, port and path-with-query):
    - `https://jwks.example.invalid/keys`;
    - `HTTPS://jwks.example.invalid/keys`;
    - `https://jwks.example.invalid:8443/keys?tenant=t`;
    - `https://192.0.2.1/keys`;
    - `https://[2001:db8::1]:8443/keys`;
    - `https://localhost:8443/keys`.
  - Rejected (exit 1, stderr starting `Error: Invalid --jwks URL:`, the URL and sentinel absent, no connection, input not read):
    - schemes: `http://`, `file:///etc/hosts`, `ftp://`, `data:,{}`;
    - no scheme or relative: `jwks.example.invalid/keys`, `/keys`;
    - hosts and credentials: `https:///keys`, `https://user@h/`, `https://user:pw@h/`, `https://@h/`;
    - ports: `https://h:/`, `https://h:0/`, `https://h:99999/`, `https://h:abc/`;
    - fragments: `https://h/k#x`, `https://h/k#`;
    - IPv6 forms: `https://2001:db8::1/`, `https://[2001:db8::1%25en0]/`, `https://[zz]/`;
    - characters: a space, a tab, `\n`, `\x00`, `\x7f`, a backslash, a non-ASCII host.

  Update `test_invalid_jwks_url_is_not_echoed`.
- [x] 5.2 Implement `_validate_jwks_url` exactly as in design §6 (standard library `urlsplit` and `ipaddress`, with a raw-string character check first) and call it as check 3 of design §5. Verify the 5.1 tests and that `rg -n 'startswith\("https' src/jwt_util.py` is empty (no prefix-only checks).

**Acceptance:** only well-formed `https` URLs reach the transport; every rejection is fixed text and happens before input is read. Commit: `feat(jwt)!: accept only well-formed https JWKS URLs`.

## 6. Header checks and key selection (D4–D8)

The JWKS document is still obtained from `PyJWKClient(url).fetch_data()` in this group; group 7 replaces only that call.

- [x] 6.1 Tests first.
  - Pre-network checks, each with zero requests asserted:
    - `alg` `none` (updates `test_unknown_key_message`), HS256 (updates `test_disallowed_algorithm_message`), `EdDSA` and a missing `alg` give the algorithm message;
    - a missing or empty `kid` gives the missing-kid message; an integer, list or object `kid` is rejected by PyJWT's header validation as `Error: Invalid token` (also in inspection), likewise with zero requests;
    - a header with `jku`/`x5u` pointing elsewhere: only the `--jwks` host is requested.
  - Key selection:
    - an unknown `kid` (no-key message);
    - a duplicate signing `kid` (ambiguity message);
    - unrelated duplicates: an `enc` key sharing the token's `kid`, and two keys sharing another `kid`, next to one signing match (success);
    - `use: enc` only, and `key_ops` without `verify` only (no-key message);
    - valid usage metadata: `use: sig`, `key_ops: ["verify"]`, both, `key_ops: ["sign", "verify"]`, neither (success);
    - malformed usage metadata: non-string `use`, `key_ops` not a list, with a non-string member, or with duplicates (key-usage message);
    - conflicting usage metadata: `use: sig` with `key_ops: ["sign"]`, `use: enc` with `key_ops: ["verify"]` (key-usage message);
    - a JWK `alg: RS256` with a PS256 token, and a non-string JWK `alg` (mismatch message);
    - an `alg`-less RSA JWK with PS256, RS384 and RS512 tokens (success);
    - EC P-256 with ES256 (success);
    - an RSA JWK with an ES256 token (fails, exit 1);
    - RSA-1024 (short-key message, and no `InsecureKeyLengthWarning` on stderr);
    - a malformed sibling key next to a valid match (success);
    - a top-level list, `{"keys": []}` and `{"keys": {}}` (key-set message; updates `test_malformed_jwks_messages`).
  - Claims:
    - expired;
    - `nbf` in the future and `iat` in the future;
    - wrong and missing `aud`;
    - `aud` present without `--aud`;
    - wrong and missing `iss` (with `--iss`);
    - non-string `iss`;
    - several `--iss`;
    - a prefix `--iss` that must not match;
    - non-string `sub`/`jti` (exit 1, fixed message);
    - `exp: [1]` (fixed message, not an internal error);
    - a token with no optional claims (success);
    - an invalid signature.
  - Success emits no warning and an empty stderr. Every failure has empty stdout, no warning and no claim values on stderr.
  - A token with an unknown `crit` header fails inspection with `Error: Invalid token` (documents D8).
- [x] 6.2 Implement:
  - `VERIFY_ALGORITHMS: Final[frozenset[str]]` (the only algorithm policy);
  - `_check_header_for_jwks`;
  - `_signing_usage` (design §7 table) and `_select_jwk`, returning a `PyJWK` bound to the token's algorithm;
  - the `jwt.decode` call with `enforce_minimum_key_length`;
  - the new messages in `_describe_jwt_error` and the selection code (design §§7, 10);
  - re-target `test_jwks_retrieval_errors_are_sanitised` from `get_signing_key_from_jwt` to `PyJWKClient.fetch_data` and key construction.

  Verify the 6.1 tests and the unchanged `test_verification_failure_messages`, `test_successful_verification`, `test_verification_accepts_any_of_several_issuers` and `test_tampered_signature_*`. Also verify that `rg -n '"RS256"' src/jwt_util.py` matches only inside the constant.

**Acceptance:** the policy is application-owned and checked before the network, key choice is unambiguous, usage-checked and algorithm-bound, existing claim semantics are kept, and verification never falls back to inspection. Commit: `feat(jwt)!: check token headers before retrieval and select JWKS keys explicitly`.

## 7. Secure and bounded JWKS retrieval (D10, D11)

- [x] 7.1 Tests first, all through `FakeHTTPSConnection`:
  - success, with exactly one request and the response and socket closed;
  - connection refused;
  - connect timeout and read timeout (both give the timeout message);
  - `ssl.SSLCertVerificationError` (the TLS message);
  - other `ssl.SSLError`;
  - HTTP 401, 404 and 500 (the unchanged retrieval message, body sentinel absent);
  - 301/302/303/307/308 with a `Location` to another `.invalid` host and to `http://`: the redirect message, exactly one request, the target never contacted, the `Location` sentinel absent;
  - non-200 2xx;
  - an empty body;
  - invalid UTF-8;
  - a UTF-8 BOM;
  - invalid JSON;
  - deeply nested JSON (`"[" * 100000`) giving the not-JSON message rather than an internal error;
  - a body of exactly 1 MiB accepted, and 1 MiB + 1 rejected, with:
    - `Content-Length` accurate,
    - `Content-Length` absent (close-delimited),
    - chunked encoding,
    - `Content-Length` understating the body (the extra is ignored, and a declared size over 1 MiB is rejected before reading),
    - `Content-Length` overstating the body (connection error);
  - the response deadline, with `time.monotonic` patched to advance per read, and with the deadline already passed when headers arrive (the timeout message);
  - the response closed on every failing path;
  - the request carries no `Authorization` or cookie header, and no `Accept-Encoding` other than http.client's default `identity`;
  - TLS: a direct connection records `verify_mode == CERT_REQUIRED`, `check_hostname` and `server_hostname` equal to the `--jwks` host;
  - proxies (D11), all with isolated environment variables:
    - `HTTPS_PROXY` set: the connection goes to the proxy, `CONNECT` names the `--jwks` host and port, TLS is configured for the `--jwks` host, exactly one JWKS request;
    - `NO_PROXY` matching the `--jwks` host: a direct connection;
    - proxy plus an `http://` URL: rejected before any connection;
    - proxy plus a redirect: not followed, one request;
    - proxy refusing `CONNECT`: the connection message, no proxy response text in the output;
  - `urllib.request._opener` is unchanged after a run.
- [x] 7.2 Implement `_fetch_jwks` and `_read_limited` and the error classification of design §§7, 8 and 10, with constants `JWKS_TIMEOUT_SECONDS = 5`, `JWKS_DEADLINE_SECONDS = 15` and `JWKS_MAX_BYTES = 1024 * 1024`. Remove `PyJWKClient`, `http.client.InvalidURL` handling and the `urllib.request.Request(jwks_url)` pre-parse. Decide, per design §13, whether the transport stays in `jwt_util.py`. Verify:
  - the 7.1 tests pass;
  - `rg -n 'PyJWKClient|urlopen|build_opener|install_opener|_create_unverified_context|CERT_NONE|check_hostname' src/` finds only the `OpenerDirector` construction comment, if any;
  - no `except Exception` exists outside the CLI boundary;
  - `uv run ruff check .` passes with no new `noqa`.
  - Outcome: the transport section is about 75 lines, so it stays in `jwt_util.py` (design §13); no packaging or mypy configuration change is needed.

**Acceptance:** one HTTPS request at most, never redirected, bounded in time and size as documented, always closed, proxies honoured without weakening any check, every failure fixed text. Commit: `feat(jwt)!: fetch JWKS over a bounded HTTPS-only transport`.

## 8. Confidentiality regression testing

- [x] 8.1 Re-target `test_jwks_retrieval_errors_are_sanitised` to inject sentinel-bearing exceptions at the new seams: fake `connect()`, fake response reads, `json.loads` and `PyJWK` construction. Cover each design §10 category, both directly and as `raise X from Y(sentinel)` chains. Assert separately that stdout is empty and that the sentinel, the URL, the query value, the `Location` value, the body, the key material (`n` value) and the token segments are absent from stdout and stderr.
- [x] 8.2 Add sentinel tests for:
  - option values (`--aud`, `--iss`, `--jwks`) on usage errors and on verification failures;
  - claim values on verification failures (for example a sentinel `sub` in an expired token);
  - debug mode, confirming that `JWT_DECODE_DEBUG=1` still shows a traceback naming the underlying exception and ends with the fixed line;
  - the existing unexpected-error boundary tests, which must pass unchanged.

  Verify that `uv run pytest -q tests/test_jwt_decode.py` passes and that `rg -n 'str\(exc|\{exc\}|\{e\}|\.reason\)|getheader\("Location' src/jwt_util.py` finds only `_connection_failure(exc.reason)`, which classifies the reason by type and never formats it.
  - Outcome: every category reaches its intended fixed message; a deliberately leaky mutation (appending exception text or key material) fails 7 of these tests.

**Acceptance:** no sensitive input appears in default output for any direct or chained failure. Commit: `test(jwt): extend confidentiality regression tests to the new failure modes`.

## 9. Documentation

- [x] 9.1 Rewrite only the `## JWT decoder (CLI)` section of `README.md`. Keep the heading, so `test_existing_sections_preserved` passes. Cover:
  - one paragraph each on inspection and verification;
  - the inspection/verification table (design §4);
  - stdin-first examples with `<placeholder>` values only (`printf '%s' "$TOKEN" | jwt-decode`, `jwt-decode --file token.jwt`, HTTPS JWKS verification with `--aud`, repeated `--iss`);
  - the exact warning line;
  - the exit-status table, updated for usage errors (including `--verify` with `--no-verify`) and URL rejections;
  - key requirements: exactly one signing key per `kid`, `use`/`key_ops` rules, `alg` matching, RSA ≥ 2048 bits;
  - network limits, stated accurately: HTTPS only, no redirects, 5 s per blocking operation, a 15 s response deadline that is checked after headers and between body reads and is not an end-to-end limit (DNS, slow headers and the read in progress are not interrupted), 1 MiB, one request, no retries, proxies honoured through a verified tunnel;
  - security limitations:
    - inspection establishes neither authenticity, validity nor authorisation;
    - verification establishes signature and configured claims only, not application authorisation;
    - the tool is intended for trusted, user-supplied endpoints and is not a URL-fetching service;
    - positional tokens are visible in shell history and process listings;
    - token input size is not limited (future consideration, D9);
  - the debug-mode warning;
  - a short "Changes in this version" list of the compatibility changes, including both-flags rejection and unknown-`crit` tokens.

  Replace the Google example URL with an `example.invalid` placeholder.
- [x] 9.2 Verify:
  - `uv run pytest -q tests/test_repo_docs.py` passes;
  - `git diff README.md` touches only the JWT section;
  - every documented command or flag exists in `jwt-decode --help`;
  - `rg -n 'eyJ' README.md` finds no real-looking tokens.

**Acceptance:** the README is accurate, concise and copyable, and other sections are untouched. Commit: `docs(jwt): document inspection, verification and transport limits`.

## 10. Packaging, final verification and push

- [x] 10.1 Run every quality gate and confirm each exits 0:
  - `uv lock --check`;
  - `uv sync --locked`;
  - `uv run ruff check .`;
  - `uv run ruff format --check .`;
  - `uv run mypy src tests`;
  - `uv run pytest -q`;
  - `uv run pytest -m packaging`;
  - `uv build` (output outside the checkout);
  - `openspec validate --all --strict`;
  - `git diff --check`.
- [x] 10.2 Run the offline check: inside the Phase 3 `sandbox-exec` network-deny profile, run `uv run --frozen pytest -q` and confirm the same pass count as in 10.1. Confirm that the JWT tests made no real network attempt (the guard reports none) and that no test is skipped or xfailed (`-rsxX` summary empty).
- [x] 10.3 Clean copy:
  - from `git archive HEAD`, run `uv sync --locked` into a temporary environment, then `uv run --frozen pytest -q`, then `uv build`;
  - check the sdist contains `tests/test_jwt_decode.py`, `tests/conftest.py`, the helpers and `uv.lock`;
  - check the wheel contains `jwt_util.py` (and any extracted transport module), `git_branch_cleanup/`, `git_common/` and `repo_organizer/`, and no tests;
  - check the wheel's METADATA `Requires-Dist` is exactly `click` and `pyjwt[crypto]>=2.15.1`.
- [x] 10.4 Smoke-test the three installed commands. Install the wheel into a fresh temporary venv and, from a directory outside the checkout, run:
  - `jwt-decode --help`;
  - `printf '%s' <synthetic unsigned token> | jwt-decode`: exit 0, warning on stderr;
  - `jwt-decode --aud x <token>`: exit 2;
  - `jwt-decode --verify --no-verify <token>`: exit 2;
  - `jwt-decode --verify --jwks http://example.invalid/k <token>`: exit 1, no network;
  - `git-branch-cleanup --help` and a disposable-repo preview;
  - `repo --root <tmp> ls`.
- [x] 10.5 Regression and hygiene:
  - the branch-cleanup and organizer test files pass with the 1.1 counts and are unmodified (`git diff --stat main` shows no changes to them);
  - `rg -n 'PRIVATE KEY|BEGIN RSA|eyJhbGciOi' -g '!uv.lock' .` finds nothing committed;
  - `git diff main --stat` is limited to `src/jwt_util.py` (and any extracted transport module), `tests/test_jwt_decode.py`, `tests/test_packaging.py`, `pyproject.toml`, `uv.lock`, `README.md`, the archived `modernise-tooling` change and synced specs, and this change's files;
  - only pyjwt, cryptography and the marker-scoped cffi entry changed in `uv.lock`;
  - normal failure output contains no token, URL, option value, response content or key material (covered by group 8, spot-checked with the installed command).
- [x] 10.6 Review the complete diff, commit the task record (`chore(openspec): record harden-jwt-decode verification`), and push `feat/jwt-hardening` to `origin`. Summarise the results, stating the tested platform (macOS arm64 only), and stop for owner review. Do not merge, open a pull request or archive this change.

## Verification record (2026-12-24, macOS arm64, Python 3.13.7)

- 10.1: every gate exits 0. `pytest -q`: 678 passed, 9 deselected (baseline 461), no skips or xfails (`-rsxX`). `pytest -m packaging`: 9 passed. `openspec validate --all --strict`: 6 passed.
- 10.2: under `sandbox-exec` with `(deny network-outbound (remote ip))` (curl to an external host fails inside it), `uv run --frozen pytest -q` gives the same 678 passed. The autouse guard reported no real network attempt.
- 10.3: from `git archive HEAD`, `uv sync --locked`, then the offline sandboxed suite (678 passed) and `uv build`. The sdist contains the tests, helpers and `uv.lock`; the wheel contains `jwt_util.py`, `git_branch_cleanup/`, `git_common/` and `repo_organizer/` and no tests; `Requires-Dist` is `pyjwt[crypto]>=2.15.1` and `click>=8.1`; the file list matches the checkout build.
- 10.4: from outside the checkout, with the wheel in a fresh venv: `--help` 0; piped inspection 0 with exactly the warning on stderr; `--aud x` 2; `--verify --no-verify` 2; `--verify --jwks http://…` 1 (URL rejected, sandboxed); unsigned token with `--verify` 1 (algorithm message, sandboxed); `git-branch-cleanup --help` and a disposable-repo preview 0; `repo --root <tmp> ls` 0. No token, query or option sentinel appeared in any output.
- 10.5: all branch-cleanup and organizer test files pass with exactly the 1.1 counts and are unmodified; no keys or real-looking tokens are committed (the only pattern hits are these task instructions); the branch diff is limited to the expected files; `uv.lock` changes only pyjwt, cryptography and the marker-scoped cffi 2.1.1 entry.

## 11. Review corrections (after 7ca3a9c)

Corrections R1–R5 from the independent review (design.md, "Review corrections"). Same branch and change; existing commits are not rewritten. Test-first: each new test is shown failing against 7ca3a9c before the fix.

- [x] 11.1 Baseline: at 7ca3a9c, record `uv run pytest -q` and `uv run pytest -m packaging` results. **Recorded:** 678 passed, 9 deselected, no skips or xfails; packaging 9 passed.
- [x] 11.2 Key usage consistency (R1, requirements "JWK key usage metadata" and "Verification keys are single-purpose"). Tests first, parametrised:
  - accepted: `use` `sig` with `["verify"]` and `["sign", "verify"]`; `key_ops` `["sign", "verify"]` without `use`; no metadata;
  - rejected with the key-usage message: `use` `sig` with `verify` plus each of `encrypt`, `decrypt`, `wrapKey`, `unwrapKey`, `deriveKey`, `deriveBits`; the same without `use`; `verify` plus an unregistered value; also when another valid key has the same `kid`;
  - an unrelated key (other `kid`) with `["verify", "encrypt"]` does not block;
  - existing malformed-metadata, non-signing and no-metadata tests still pass unchanged.
  Implement in `_is_signing_key` only. Commit: `fix(jwt): reject mixed-purpose JWK key operations`. **Outcome:** 21 new cases failed at 7ca3a9c (the mixed-purpose keys were accepted); all pass after the fix, and the JWT suite has 397 tests.
- [x] 11.3 Parse-time usage errors (R2, requirement "Command-line parsing errors do not disclose values"). Sentinel tests first, asserting stdout and stderr separately and exit 2, for: extra positional arguments (before and after options, with `--verify`, two and three extras); `--file` with a missing file, a directory and an unreadable file; unknown long, short and `--name=value` options; a flag given a value; a value option with no value; existing blank-value, conflict and verification-option errors. Also assert the exact new messages and Click's option-name suggestions, that successful invocations are unchanged, that `JWT_DECODE_DEBUG=1` shows the same sanitised usage errors, and that existing verification and transport error tests still pass. Implement with a `click.Command` subclass (`allow_extra_args`, `parse_args`) and a `click.File` subclass (design §5); no `sys.argv` access. Commit: `fix(jwt): keep command-line values out of usage errors`. **Outcome:** 22 new cases failed at 278ab6e (extra arguments, `--file` paths and unknown option names were echoed); the option-misuse and unchanged-success tests passed before and after, as intended; the JWT suite has 425 tests, all passing.
- [x] 11.4 Installed entry point (R2, R5). In `tests/test_packaging.py`, run the installed `jwt-decode` with a test-only `sitecustomize.py` on `PYTHONPATH` that records and refuses all resolution and socket connections and serves a canned JWKS through `HTTPSConnection.connect` (design §12). Cover: RS256 verification of a token signed with an in-memory key (exit 0, empty stderr), a signature from another key (exit 1), a refused connection (exit 1), each with exactly one recorded connection to the `.invalid` host and no recorded resolution; and the parse-time sentinel cases (exit 2, no sentinel in stdout or stderr). Commit: `test(jwt): verify the installed command offline with an injected transport`. **Outcome:** packaging 18 passed (was 9). Against the 278ab6e source, the four value-bearing usage cases failed (extra argument, missing file, unknown option, typo) and the rest passed. Note: the installed environment resolves the newest Click the wheel allows (8.5.1, against 8.3.1 in the lock), whose option suggestions differ, so the installed test checks the fixed prefix rather than the suggestion.
- [x] 11.5 README (R3): replace the `<…>` placeholders in the verification example with `https://idp.example.invalid/.well-known/jwks.json`, `my-api` and `https://idp.example.invalid/`, and the `curl -sI <url>` hint likewise. Document the parse-time confidentiality and the single-purpose key rule in the existing bullets. Commit: `docs(jwt): use shell-safe example values`. **Outcome:** the extracted example passes `bash -n`; the second, placeholder-only `--iss` was dropped (repetition is still described in the text); README tests pass.
- [x] 11.6 Run every gate in 10.1, the offline sandbox run (10.2) and the hygiene checks (10.5). Record before-and-after results below. The report must not mention a `--leeway` option (none exists) and must state that DNS resolution has no timeout while connect (per address), TLS handshake, send and each read are limited to 5 s (R4). Commit `chore(openspec): record harden-jwt-decode review corrections`, push `feat/jwt-hardening`, and stop for final review. Do not merge, open a pull request or archive this change.

## Review-correction record (2026-12-24, macOS arm64, Python 3.13.7)

| | Before (7ca3a9c) | After |
|---|---|---|
| `uv run pytest -q` | 678 passed, 9 deselected | 734 passed, 18 deselected |
| JWT tests | 369 | 425 |
| `uv run pytest -m packaging` | 9 passed | 18 passed |
| Other test files | 309 | 309 (unchanged) |

- Every 10.1 gate exits 0; no skips or xfails (`-rsxX`); the three pre-existing conditional `pytest.skip` calls (running as root, missing `uv`, a system `fzf`) are unchanged and did not trigger.
- Offline: under the `sandbox-exec` network-deny profile (curl fails with exit 7), `uv run --frozen pytest -q` gives the same 734 passed. The packaging tests need the package index for `uv pip install`, so they ran outside the sandbox; their JWT transport is the injected offline one, and they assert that no resolution or real connection was attempted.
- Hygiene: no Git-utility source or test changed; `uv.lock` and `pyproject.toml` unchanged since 7ca3a9c; no keys or real-looking tokens committed.
- Timeouts, stated accurately (R4): the 5 s timeout applies to the connection attempt to each resolved address, the TLS handshake, sending the request and each read. Host-name resolution (`getaddrinfo`) has no timeout. The 15 s deadline is checked after the headers arrive and before each body read; it does not bound resolution, header reception or a read already in progress. There is no `--leeway` option; `exp`, `nbf` and `iat` are checked with no leeway.

## Workflow follow-up

- The owner reviews the pushed branch and decides on the pull request.
- Archive `harden-jwt-decode` after merge, syncing `jwt-decoding`.
- Optional follow-up change: a token-input size cap (D9).
