# Proposal: Harden `jwt-decode`

Status: approved by the owner on 2026-12-24 with the decisions recorded in design.md ("Owner decisions").

## Why

`jwt-decode` is a local debugging utility. It inspects tokens by default and can optionally verify them against a JWKS. Phase 3 sanitised its error output and recorded six security findings for a separately scoped change (archived `modernise-tooling` design, "Security findings"). Inspection of the current source and of PyJWT confirms these findings, and it found more:

- **Inspection looks authoritative.** Decoded claims are printed with no indication that nothing was verified.
- **Ineffective options are silently accepted.** `--jwks`, `--aud` and `--iss` are ignored without `--verify`. For example, `jwt-decode --aud x TOKEN` exits 0 and appears to have checked the audience.
- **The JWKS transport is unsafe.** PyJWT 2.10.1's `PyJWKClient` uses `urllib.request.urlopen`, which:
  - accepts `http://`, `file://`, `ftp://` and `data:`;
  - follows redirects, including HTTPS→HTTP;
  - uses a 30 s timeout;
  - reads the whole response with no size limit.
- **Token-controlled values reach the network before validation.** An unsigned (`alg: none`) token, or a token without a `kid`, causes two JWKS fetches before it is rejected, because PyJWKClient refreshes on a `kid` miss.
- **The dependencies have published advisories.** The locked PyJWT 2.10.1 is affected by 16 published advisories, and the locked cryptography 46.0.3 by 7. The PyJWT advisories cover the scheme allowlist, redirects, the algorithm-allowlist bypass with `PyJWK`, `kid` refresh amplification, recursion DoS and others. The fixes are available in PyJWT 2.15.1 and cryptography ≥ 50.0.0 (design.md §9).

## What Changes

- **Inspection warning.** Every successful inspection prints exactly one line to stderr: `WARNING: Signature not verified. Do not trust these claims.`
  - Stdout is unchanged.
  - The warning is not printed on failure, on `--help` or after successful verification.
  - There is no option to suppress it.
- **Verification-only options.** **BREAKING**: `--jwks`, `--aud` and `--iss` now require `--verify`. Without it they are usage errors (exit 2), checked before any input is read. Blank values for these options are also usage errors.
- **Conflicting flags.** **BREAKING**: `--verify` and `--no-verify` become two independent flags, and giving both, in either order, is a usage error (exit 2). Inspection stays the default and `--no-verify` stays valid on its own. `--help` lists the two flags separately.
- **HTTPS-only JWKS URLs.** **BREAKING**: `--jwks` must be an absolute `https://` URL with a host. The following are rejected with a fixed message (exit 1), before the token is read:
  - embedded credentials;
  - fragments;
  - malformed or out-of-range ports;
  - control characters or whitespace;
  - backslashes;
  - unbracketed or zoned IPv6 addresses.
- **Bounded transport.** JWKS retrieval uses a restricted standard-library opener:
  - HTTPS only, with certificate and hostname verification;
  - **BREAKING**: redirects are never followed;
  - a 5 s timeout on each blocking socket operation, and a 15 s response deadline checked once headers arrive and between body reads (not a strict end-to-end limit: DNS resolution, header reception and the read in progress are not interrupted);
  - a 1 MiB response limit, enforced while reading;
  - exactly one request per invocation, with no retries;
  - responses are always closed;
  - `HTTPS_PROXY`/`NO_PROXY` are still honoured, through a `CONNECT` tunnel with TLS verified against the `--jwks` host, so a proxy cannot bypass the URL policy, the redirect restriction or certificate verification.
- **Pre-network token checks.** In verification mode the token's `alg` must be in the application-owned allowlist and its `kid` must be a non-empty string before anything is fetched. `jku`, `x5u`, `jwk` and `x5c` header values are never used.
- **Explicit key selection.** Exactly one signing key in the JWKS must match the `kid`; unrelated duplicate identifiers do not matter. Key usage metadata is enforced: `use`, when present, must be `sig`; `key_ops`, when present, must be a valid array containing `verify` and no operation other than `sign` and `verify`, with or without `use` (single-purpose keys, RFC 7517 §4.3); malformed, conflicting or mixed-purpose metadata is rejected; keys without these fields are still accepted. If the key declares an `alg`, it must equal the token's `alg`. The key is then bound to that algorithm through PyJWT's `PyJWK`. RSA keys shorter than 2048 bits are rejected.
- **Dependency upgrades.** The PyJWT floor is raised to `pyjwt[crypto]>=2.15.1`. The lockfile is updated with `uv lock --upgrade-package` for `pyjwt` and `cryptography` only.
- **Error messages.** New fixed, actionable messages cover the new failure modes. All JWKS retrieval failures keep the `Error: Could not retrieve the JWKS` prefix and exit 1. The `JWT_DECODE_DEBUG=1` behaviour is unchanged.
- **Command-line confidentiality.** Usage errors that Click raises while parsing, before the command's own error handling, no longer echo unexpected extra arguments, `--file` paths or unknown option names. They keep exit 2, the option names and an actionable reason, through a `click.Command` subclass and a `click.File` subclass (no manual `sys.argv` parsing).
- **Documentation.** The README JWT section gains:
  - an inspection-versus-verification table;
  - stdin-first examples with shell-safe `.invalid` example values;
  - the network limits;
  - the compatibility notes;
  - the security limitations.

## Capabilities

### New Capabilities

None. All behaviour belongs to the existing `jwt-decoding` capability.

### Modified Capabilities

- `jwt-decoding`:
  - inspection now warns, and verification-only options are rejected rather than ignored;
  - the JWKS URL policy and transport limits are specified;
  - the pre-network token checks and key-selection rules are specified;
  - the sanitised-message and confidentiality requirements are extended to the new failure modes and to Click's parse-time usage errors.

`tool-packaging` and `developer-tooling` are unchanged. Runtime dependencies remain exactly `click` and `pyjwt[crypto]`, and the default tests remain offline. Only the existing requirements are re-verified.

## Impact

- **Code:** `src/jwt_util.py` remains a single module unless the transport grows into a substantial, independently testable unit, in which case a small private module is pre-approved (design.md §13).
- **Tests:**
  - `tests/test_jwt_decode.py`: JWKS tests move from `urlopen` and `PyJWKClient` mocks to a fake HTTPS connection, guarded by an autouse socket guard that also isolates tests from inherited and operating-system proxy settings. The guard lands before the dependency upgrade, and no test is ever skipped or marked xfail;
  - `tests/test_packaging.py`: the installed-command smoke test also asserts the warning.
- **Dependencies:**
  - `pyproject.toml`: the PyJWT floor;
  - `uv.lock`:
    - pyjwt 2.10.1 → 2.15.1;
    - cryptography 46.0.3 → 51.0.1;
    - `cffi` 2.1.1 is added only for Python ≥ 3.15, as cryptography's own markers require.

  No new packages.
- **Docs:** the `README.md` JWT section only.
- **Compatibility:** scripts that pass `--aud`, `--iss` or `--jwks` without `--verify`, pass both `--verify` and `--no-verify`, use `http://` JWKS URLs, rely on redirects, or parse stderr after inspection must be adjusted. Tokens with unknown `crit` headers can no longer be inspected (PyJWT behaviour, D8). Some error texts become more specific. Exit codes keep their meanings (design.md §10). Stdout is unchanged.
- **Out of scope:**
  - signing or editing tokens;
  - OIDC discovery or login flows;
  - caching;
  - JWE;
  - configuration files;
  - new CLI features beyond splitting `--verify`/`--no-verify` (including any `--insecure`, timeout or size flag);
  - mandatory `exp`, `iss` or `aud`, and configurable leeway;
  - a token input size limit (deferred, D9);
  - CI changes;
  - publishing;
  - changes to `git-branch-cleanup` or `repo`.
