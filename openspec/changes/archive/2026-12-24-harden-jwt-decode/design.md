# Design: Harden `jwt-decode`

See proposal.md for motivation and scope. Normative behaviour is in `specs/jwt-decoding/spec.md`. This document explains how and why.

## Context

### 1. Current implementation assessment (HEAD `08a4db5`)

Established from `src/jwt_util.py`, `tests/test_jwt_decode.py`, the installed PyJWT 2.10.1 sources and live probes.

| Area | Current behaviour | Evidence |
|---|---|---|
| Inspection | `decode_no_verify` calls `jwt.get_unverified_header` and then `jwt.decode(verify_signature=False)`. It makes no network calls and prints no indication that the claims are unverified. | `jwt_util.py:117-126` |
| Ignored options | `--jwks/--aud/--iss` are accepted and silently ignored without `--verify`. A test pins this. | `jwt_util.py:280-285`, `test_inspection_ignores_verification_options` |
| `--verify --no-verify` | Click's combined boolean flag: the last flag given wins, silently. | probe |
| Blank values | `--aud ""` is passed through to PyJWT. | probe |
| URL check | `urllib.request.Request(url)` only rejects strings without a scheme. `http`, `file`, `ftp` and `data` reach `urlopen`. | `jwt_util.py:165-170` |
| Transport | `PyJWKClient(url)` with defaults: `urlopen`, a 30 s timeout, the default opener (follows redirects, including HTTPS→HTTP), and `json.load(response)` with no size bound. | PyJWT 2.10.1 `jwks_client.py:52-68` |
| Refresh | A `kid` miss calls `get_signing_keys(refresh=True)`, which makes a second request. A token without `kid`, or `alg: none`, therefore causes two fetches before it is rejected. | `jwks_client.py:96-110` |
| Key binding | `get_signing_key_from_jwt(...).key` passes the raw key with a hard-coded RS/ES/PS allowlist, so the algorithm is the token's `alg` constrained by the allowlist. | `jwt_util.py:137-155` |
| Key selection | Keys are filtered to `use` in {`sig`, absent} with a truthy `kid`. The first `kid` match wins, so duplicates are silently ambiguous. | `jwks_client.py:83-124` |
| Claims (2.10.1) | `exp`/`nbf`/`iat` are checked when present, with leeway 0. `aud` is required when `--aud` is given and is rejected if present without `--aud`. `iss` must be in the `--iss` list when given. `sub`/`jti`, when present, must be strings. A non-integer `exp` such as `[1]` raises `TypeError`, which is reported as "Unexpected internal error". | `api_jwt.py:236-430`, probe |
| Errors | Fixed messages, `JwtDecodeError` (exit 1), a sanitising boundary, and `JWT_DECODE_DEBUG=1`. This holds. | Phase 3 |
| Token input | Positional → `--file` → stdin. `read()` is unbounded. | `jwt_util.py:195-209` |
| Test network guard | No suite-wide guard exists. The JWT tests mock `urllib.request.urlopen` or `PyJWKClient.fetch_data`, and one test patches `socket.create_connection`. Offline operation was verified by a process sandbox in Phase 3. | `test_jwt_decode.py:92-110, 636-644` |

**Confirmed by probe in an isolated copy with PyJWT 2.15.1:**
- PyJWKClient now uses `build_opener(...).open`, so the existing `urlopen` mocks are bypassed.
- `test_unavailable_jwks_endpoint` then passes only because a real DNS lookup of `jwks.example.invalid` fails. `socket.getaddrinfo` was called.
- 4 tests fail outright.

Mocking `urlopen` is therefore not a sufficient guard. §12 addresses this.

### 2. Threat model (local CLI)

The tool is run by a developer on their own machine, on tokens and URLs that the developer supplies. It is **not** a server, and it does not fetch URLs on behalf of others.

| Threat | In scope? | Treatment |
|---|---|---|
| A user mistakes inspected claims for verified ones | Yes, the primary risk | Stderr warning; docs |
| A user believes `--aud`/`--iss` were checked without `--verify` | Yes | Usage error |
| Network attacker on path (café Wi-Fi, proxy) substitutes the JWKS so a forged token "verifies" | Yes | HTTPS only, TLS verification, no redirects |
| Typo or misconfiguration (`http://`, a `file:` path) silently weakens verification | Yes | URL policy |
| Hostile or broken JWKS endpoint returns huge, slow or deeply nested responses | Yes (availability of the CLI) | Timeout, deadline, size cap, recursion mapping |
| Attacker-crafted token (from a log or bug report) drives network access through `kid`/`jku`/`x5u`, or triggers algorithm confusion | Yes | No token-derived URLs, pre-network header checks, application-owned allowlist, key bound to algorithm |
| Secrets leak through error output or shared logs | Yes | Fixed messages (kept), with new categories |
| SSRF against internal networks | **No** | The user chooses the URL and could equally run `curl`. No private-IP block (§6). |
| A local attacker reading process listings or shell history | Documented only | stdin/`--file` guidance |
| A compromised IdP or trust store | No | Outside the tool's control |

### 3. Trust boundaries

1. **CLI arguments and the environment**: trusted intent, but untrusted *form*, so they are validated (option combinations, blank values, URL syntax). `HTTPS_PROXY`/`NO_PROXY` and `SSL_CERT_FILE`/`SSL_CERT_DIR` are the user's environment and are honoured, as they are today.
2. **The token**: untrusted. Its header (`alg`, `kid`, `jku`, `x5u`, `crit`) and payload are attacker-controlled until a signature check succeeds. Only `alg` and `kid` are read before verification, and only to *select* among application-approved options.
3. **The JWKS response**: semi-trusted. It is authenticated by TLS to the user-named host, but its size, shape and timing are untrusted.
4. **PyJWT and cryptography**: trusted libraries. The tool does not reimplement JOSE or cryptography.

## Goals / Non-Goals

**Goals:**
- Make inspection and verification visibly distinct.
- Fail closed on ambiguous input.
- Give the transport fixed resource bounds.
- Stay a single small module with explicit control flow.
- Keep tests deterministic and offline.

**Non-Goals:**
- A general HTTP client, caching or retry.
- OIDC discovery.
- Custom JOSE parsing.
- Private-network restrictions.
- New CLI flags.
- Changes to the token-input size limit (§11).

## Decisions

### 4. Inspection versus verification

| | Inspection (default, `--no-verify`) | Verification (`--verify --jwks URL`) |
|---|---|---|
| Network | Never | Exactly one HTTPS GET to `--jwks` |
| Signature | Not checked | Checked with PyJWT against a key bound to the token's allowlisted `alg` |
| `exp`/`nbf`/`iat`/`aud`/`iss` | Not checked | Checked (spec: Registered claim validation) |
| Unsigned or expired tokens | Shown | Rejected |
| Stdout | Header and payload | Identical rendering |
| Stderr on success | `WARNING: Signature not verified. Do not trust these claims.` | Empty |
| Accepts `--aud`/`--iss`/`--jwks` | No (usage error) | Yes |

The warning is written with `click.echo(..., err=True)` *after* `pretty_print_jwt` returns, so any failure before that point leaves no warning. Plain text is used, with no `style()` call. `pretty_print_jwt`, `format_timestamp_fields` and `decode_no_verify` are unchanged. A successful verification does not mean the token is appropriate for any particular application: it establishes signature validity plus the configured claims only. The README states this.

### 5. Option validation

**Order of checks** at the top of the command body, before `_read_token_from_inputs`:
0. Both `--verify` and `--no-verify` given → `click.UsageError`, exit 2: `--verify and --no-verify cannot be used together. Use --verify --jwks URL to verify, or --no-verify (the default) to inspect.` (D3.)
1. Without `--verify`, any of `--jwks`, `--aud` or `--iss` given → `click.UsageError`, exit 2. The message lists the given options in the fixed order `--jwks, --aud, --iss` and shows `Add --verify --jwks URL, or remove them.`
2. With `--verify` and no `--jwks` → the existing message, unchanged.
3. `--jwks` fails the URL policy (§6) → `JwtDecodeError("Invalid --jwks URL: <reason>")`, exit 1.

**Blank values** are rejected by one small Click `callback` shared by `--jwks`, `--aud` and `--iss`. It raises `click.BadParameter("must not be empty")`, and Click renders this as `Invalid value for '--aud': must not be empty` without echoing the value, exit 2. Values are not otherwise stripped or normalised, which preserves today's exact-match semantics.

**`--verify --no-verify` (D3, owner decision: reject).** Click's combined `--verify/--no-verify` is one boolean parameter whose last occurrence wins, so it cannot tell that both were given. The combined declaration is therefore replaced by two independent Click flags:

```python
@click.option("--verify", "verify", is_flag=True, default=False, help=...)
@click.option("--no-verify", "no_verify", is_flag=True, default=False, help=...)
```

Check 0 rejects `verify and no_verify`. Click's own parser does all argument handling; there is no `sys.argv` inspection. Default inspection (neither flag) and explicit `--no-verify` behave as before. `--help` now lists `--verify` and `--no-verify` as two lines instead of `--verify / --no-verify`, so `test_help_lists_every_option` is updated. Check 0 runs first, so a conflict is reported even when verification options are also given.

**Exit status for a bad URL.** The URL is syntactically an option value, but today it is an exit-1 `Error: Invalid --jwks URL`, and the spec scenario pins exit 1. **Recommendation:** keep exit 1 and the existing prefix, adding a fixed reason. A blank `--jwks` is exit 2, like other blank values. (Decision D2.)

`--file` is opened by `click.File` during parsing (an existing usage error) but is not *read* until after validation.

**Parse-time errors (review correction R2).** Click reports some usage errors while parsing, before the command body and its error handling run, and three of them echo values: `Got unexpected extra argument (<value>)`, `Invalid value for '--file': '<path>': <reason>` and `No such option: <name>` (for `--jwk=https://…` Click reports `--jwk`, and a token starting with `-` is reported as an option). All are replaced through supported Click extension points, without reading `sys.argv`:
- the command uses a small `click.Command` subclass with `allow_extra_args=True`. Its `parse_args` calls Click's own and then, if Click left extra arguments in `ctx.args`, raises a fixed usage error: `Got unexpected extra arguments (not shown). Pass at most one TOKEN argument, or use --file or standard input.` It also converts `click.NoSuchOption` into one with the fixed message `No such option (not shown).`, keeping Click's suggestions, which are always existing option names;
- `--file` uses a `click.File` subclass that converts Click's open failure into `cannot open the file: <strerror>`, taking the operating-system reason (for example `No such file or directory`) from the `OSError` that Click chains, and never the path.

Other parse-time errors already contain only option names (`Option '--verify' does not take a value.`, `Option '--aud' requires an argument.`, the blank-value callback) and are unchanged, as are every success path and every message raised in the command body. The extra-argument check runs at the same point as Click's own check, after options are processed. `JWT_DECODE_DEBUG` never applied to usage errors and still does not, so the sanitised message is shown in debug mode too; the values are the user's own command line.

### 6. JWKS URL policy

`_validate_jwks_url(url) -> None` raises `JwtDecodeError` with a fixed reason. Checks run in this order:
1. **Characters, on the raw string, before parsing.** Reject any character outside printable ASCII (`0x21`–`0x7E`), so control characters, spaces, DEL and non-ASCII are rejected, and reject `\`. This is done first because `urllib.parse.urlsplit` silently strips tab, CR and LF and leading C0 characters, and because a backslash is interpreted differently by WHATWG and RFC 3986 parsers. Internationalised hosts must be given in punycode. Reason: *contains characters that are not allowed*.
2. **Parse.** Call `urllib.parse.urlsplit`. A `ValueError` (for example an invalid bracketed IPv6 address) → *is malformed*.
3. **Scheme.** `scheme.lower() != "https"` → *only https:// URLs are supported*. This also covers `http`, `file`, `ftp`, `data`, scheme-less values and relative URLs.
4. **Userinfo.** `"@" in netloc` → *must not contain a user name or password*. Checking the `@` rather than `.username` also rejects the empty-userinfo form `https://@host/`.
5. **Host.** `hostname` is empty → *must include a host*. If the netloc host is bracketed, the content must parse with `ipaddress.IPv6Address` and must not contain `%` (zone IDs) → *invalid IPv6 address*. An unbracketed host containing `:` beyond the port is rejected by `urlsplit`'s port parsing.
6. **Port.** Reading `.port` raises `ValueError` for non-numeric or out-of-range ports → *invalid port*. Port `0`, or a netloc ending in `:` with an empty port → *invalid port*.
7. **Fragment.** `"#" in url` (even an empty fragment) → *must not contain a fragment*.

Paths, query strings and percent-encoding are passed through unchanged. Query parameters may hold tokens, so neither the URL nor any of its parts appears in any message.

**Private, loopback and link-local addresses are allowed.** Developers commonly point at internal IdPs, or at `https://localhost:8443` during IdP development. The user is the only source of the URL, so blocking these protects nothing (§2), and a block would also be bypassable through DNS. TLS verification still applies, so a local IdP needs a certificate trusted through the system store or `SSL_CERT_FILE`. The README states that the tool is meant for user-supplied, trusted JWKS endpoints and is not a server-side URL fetcher.

### 7. JWKS transport

PyJWT 2.15.1's `PyJWKClient` fixes the scheme and redirect advisories, but it still:
- allows `http`;
- reads with `json.load` and no bound;
- applies only a per-operation timeout;
- hides the response object.

Its 30 s refresh cooldown happens to give one request per fresh client, but only through cache timing. Configuring it to meet the spec would mean overriding its `fetch_data`, at which point PyJWKClient contributes only `kid` matching. **Decision:** fetch the document with the standard library, and use PyJWT's public `PyJWK` for key construction and `jwt.decode` for verification.

```text
_fetch_jwks(url) -> Any                          # one request, bounded, closed
  opener = urllib.request.OpenerDirector()       # NOT build_opener: no default handlers
  add: ProxyHandler()                            # honours HTTPS_PROXY/NO_PROXY as today
       UnknownHandler()                          # any other scheme -> URLError
       HTTPSHandler(context=ssl.create_default_context())   # verify cert + hostname
       HTTPDefaultErrorHandler(), HTTPErrorProcessor()       # non-2xx -> HTTPError
  # No HTTPRedirectHandler, HTTPHandler, FileHandler, FTPHandler or DataHandler,
  # so 3xx becomes an HTTPError and no other scheme can be reached.
  with opener.open(Request(url, headers={"Accept": "application/json"}),
                   timeout=5) as response:
      status != 200      -> JWKS retrieval error
      body = _read_limited(response)             # §8
  body.decode("utf-8") (strict)  -> "not valid JSON" on failure
  json.loads(...)                -> "not valid JSON" on JSONDecodeError, ValueError
                                    (including int-digit limits) or RecursionError
```

- A new opener is built for each call, and `install_opener` is never used, so global state is untouched.
- Only http.client's default `Accept-Encoding: identity` is sent, so compressed responses are never requested or decoded (no compression bombs); a compressed body would simply fail as not-JSON.
- No `Authorization` header is sent.
- The default `User-Agent` is unchanged.
- `HTTPError` objects are closed explicitly (they hold the socket).

**Key selection** (`_select_jwk(document, kid, alg) -> PyJWK`):
- The document is not a JSON object, or `keys` is missing, not a list or empty → "does not contain a usable key set". This is the existing message. A top-level list previously produced the no-key message; it now uses this one.
- Only dict members with `kid == token kid` are considered. All other members are ignored without inspection, so malformed or duplicated *unrelated* keys never affect the result (D4).
- Each considered member's key usage metadata is classified (`_signing_usage(member) -> bool`, RFC 7517 §§4.2–4.3, D5):

  | `use` | `key_ops` | Result |
  |---|---|---|
  | absent | absent | signing |
  | `"sig"` | absent, `["verify"]` or `["sign", "verify"]` | signing |
  | absent | `["verify"]` or `["sign", "verify"]` | signing |
  | `"sig"` or absent | contains `"verify"` and any value other than `"sign"`/`"verify"` | **mixed-purpose** |
  | other string | absent, or valid without `"verify"` | non-signing (ignored) |
  | absent | valid without `"verify"` (including `[]`) | non-signing (ignored) |
  | `"sig"` | valid without `"verify"` | **conflict** |
  | other string | valid and contains `"verify"` | **conflict** |
  | not a string | any | **malformed** |
  | any | not a list, a non-string member, or duplicate members | **malformed** |

  Malformed, conflicting or mixed-purpose metadata on a considered member → a new key-usage message, failing closed even if another candidate exists, because the member's intended role is unknown. Values are compared exactly (case-sensitive).

  **Mixed-purpose policy (review correction R1).** RFC 7517 §4.3 says unrelated key operations SHOULD NOT be combined and that `use` and `key_ops` SHOULD be consistent; `sign` and `verify` are the related pair. A `key_ops` that contains `verify` may therefore contain only `sign` and `verify`. Anything else (`encrypt`, `decrypt`, `wrapKey`, `unwrapKey`, `deriveKey`, `deriveBits`, or an unregistered value) is rejected, **with or without `use`**: without `use`, `key_ops` is the only statement of purpose, and a key declared for both verification and encryption is just as contradictory. Unregistered values are rejected rather than ignored, because their meaning is unknown and the RFC lets a key's purpose be restricted only, never widened. A `key_ops` without `verify` (for example `["encrypt", "sign"]`) is not a signing key and is ignored as before. The commit at 7ca3a9c accepted `{"use": "sig", "key_ops": ["verify", "encrypt"]}`; an independent review found this.
- Candidates are the considered members classified as signing.
  - 0 candidates → the existing no-matching-key message.
  - More than 1 → a new ambiguity message (D4).
- If the candidate has an `alg` and it is not the token's `alg` → a new mismatch message (RFC 7517 §4.4, RFC 8725 §3.1) (D5). A non-string `alg` never equals the token's `alg`, so it gets the same message.
- `PyJWK(candidate, algorithm=token_alg)` binds the key to the allowlisted algorithm. PyJWT then:
  - checks that the key type fits the algorithm (an RSA key with ES256 → `InvalidKeyError`);
  - refuses any other algorithm during `decode` (the GHSA-jq35 fix).

  Construction failures are mapped to the existing key-set message.
- Binding to the *token's* algorithm, rather than the JWK's inferred algorithm, keeps today's support for PS256/RS384/RS512 tokens with RSA JWKs that omit `alg`. PyJWK's inference would otherwise bind every such key to RS256 (probe: `InvalidAlgorithmError`). The algorithm is still application-approved, because the token's `alg` passed the allowlist before any network access.
- Unusable *other* members of the set no longer matter, because only the candidate is loaded.

**Verification call:**
```python
jwt.decode(
    token,
    key=pyjwk,
    algorithms=list(VERIFY_ALGORITHMS),
    audience=aud,
    issuer=list(iss) or None,
    options={"enforce_minimum_key_length": True},
)
```
`VERIFY_ALGORITHMS: Final = frozenset({...9 RS/ES/PS...})` is the single policy constant. It is used by the pre-network header check and by `decode`. With `enforce_minimum_key_length`, an RSA key under 2048 bits raises `InvalidKeyError` instead of emitting `InsecureKeyLengthWarning`. That warning would otherwise print library text and a file path on stderr. In the decode phase the error is mapped to a fixed "shorter than the 2048-bit minimum" message (D6). EC curves are validated per algorithm by PyJWT ≥ 2.11.

**Pre-network header checks** (`_check_header_for_jwks(token) -> tuple[alg, kid]`):
- Call `jwt.get_unverified_header`. Errors → the existing malformed-token message.
- `alg` must be a `str` in `VERIFY_ALGORITHMS`, otherwise the existing "algorithm is not allowed" message.
- `kid` must be a non-empty `str`, otherwise a new message (D7). PyJWT ≥ 2.15 already rejects a non-string `kid` inside `get_unverified_header` with `InvalidTokenError` (shown as `Error: Invalid token`, also in inspection); that is accepted like the `crit` behaviour (D8) rather than re-parsing the header ourselves. Missing and empty `kid` values reach our check and get the specific message. Either way, nothing is fetched.
- `jku`, `x5u`, `jwk` and `x5c` are never read.

**Proxies (D11).** `ProxyHandler()` with no arguments reads proxies exactly as `urlopen` does today: `HTTPS_PROXY`/`https_proxy` and `NO_PROXY`/`no_proxy`, and on macOS, when no proxy variable is set, the system proxy settings. For an `https` request, `ProxyHandler.proxy_open` always returns `None` after `Request.set_proxy`, which keeps the request type `https` and sets a tunnel host. The request is therefore always handled by our `HTTPSHandler`, which connects to the proxy, issues `CONNECT host:port`, and then performs TLS with `server_hostname` set to the `--jwks` host, verified by our context. Consequently:
- the URL policy runs before any opener exists, so a proxy cannot admit a rejected URL;
- there is still no redirect handler, so a 3xx through the tunnel is the same redirect error;
- certificate and host-name verification are against the `--jwks` host, not the proxy;
- a proxy that refuses `CONNECT` produces an `OSError` and the connection message.

Proxy credentials in a proxy URL are the user's own environment and are sent only to the proxy (urllib moves `Proxy-Authorization` to the tunnel request). No other proxy behaviour is added.

**Redirect policy.** Redirects are never followed, including HTTPS→HTTPS, so the verified key provenance is exactly the URL the user typed. A 3xx produces `Could not retrieve the JWKS: the --jwks URL responded with a redirect, which is not followed; use the final HTTPS URL`. The `Location` value is never shown. Users can find the final URL with `curl -sI`.

### 8. Resource limits

| Limit | Value | Rationale |
|---|---|---|
| Per-operation timeout | **5 s** | Passed to `opener.open(timeout=)`. It applies to each blocking socket operation: connect, TLS handshake, send and each `recv`. It is *not* an overall deadline. 5 s is generous for an interactive tool on a working network and is 6× shorter than PyJWT's 30 s. |
| Response deadline | **15 s** from the start of the request, checked after `opener.open` returns (headers received) and before every body read | Without it, a server trickling one byte every 4.9 s could hold the CLI for days within 1 MiB. See "Deadline guarantees" below for exactly what it does and does not bound. |
| Body size | **1 MiB** (1,048,576 bytes) | Real JWKS are 1–20 KiB. Large multi-tenant sets with x5c chains stay well under 200 KiB. 1 MiB leaves about 50× headroom and caps memory use. |
| Requests | **1** | No refresh on a `kid` miss and no retry. A one-shot CLI has no stale cache to refresh. |
| Redirects | 0 | §7 |

**Deadline guarantees (D10).** The deadline is a cooperative check, not a wall-clock alarm. It guarantees that no *new* body read starts after 15 s, so the body phase ends at most one blocking operation (≤ 5 s) after the deadline. It does **not** bound:
- host-name resolution (`getaddrinfo` ignores socket timeouts);
- connection set-up through a proxy, the TLS handshake and the request, beyond 5 s per blocking operation;
- reception of the status line and headers: each `recv` is bounded by 5 s, but a server sending header bytes slowly can stretch this phase (http.client caps header count and line length, which limits but does not eliminate it). The deadline is checked as soon as headers are complete.

Threads, signals or async I/O would be needed for a hard end-to-end limit, which is disproportionate for a local CLI. The README states these limits in these terms and does not call the deadline an end-to-end guarantee.

`_read_limited(response, deadline)`:
- If `time.monotonic()` is already past the deadline when reading would begin, reject as a timeout.
- If `Content-Length` parses as an integer > 1 MiB, reject before reading.
- Otherwise loop `response.read1(65536)`, accumulating until EOF, a total above 1 MiB (reject), or `time.monotonic()` past the deadline before the next read (reject as a timeout).
- A missing `Content-Length` (chunked or close-delimited) is handled by the loop.
- If `Content-Length` understates the body, `http.client` stops at the declared length and the rest is ignored. If it overstates the body, `HTTPResponse.read1` returns end-of-file early instead of raising, so `_read_limited` checks the remaining declared length at end-of-file and raises `IncompleteRead`, which is reported as a connection error.

The `with` block closes the response on every path. HTTP errors are closed in the `except` path.

No configuration flags are added for these values. They are module constants that tests can monkeypatch.

### 9. Dependency security review

All versions were verified in `uv.lock` (pyjwt 2.10.1, cryptography 46.0.3, cffi 2.0.0, click 8.3.1) against OSV and the GitHub Advisory Database (queried on 2026-12-24) and the PyJWT changelog.

**PyJWT 2.10.1.** The table lists the advisories whose affected ranges include 2.10.1 and which matter here.

| Advisory | Fixed in | Applies to this CLI? |
|---|---|---|
| GHSA-993g-76c3-p5m4 / CVE-2026-48522: no scheme allowlist (`file://`, `ftp://`, `data:`) | 2.13.0 | **Yes.** `--jwks file:///…` lets a local key substitute. Mitigated independently by §6. |
| GHSA-9v7f-9g4p-ffgj / CVE-2026-102267: PyJWKClient follows redirects | 2.14.0 | **Yes**, including HTTPS→HTTP. Mitigated by §7. |
| GHSA-jq35-7prp-9v3f / CVE-2026-48523: algorithm allowlist bypass with `PyJWK` keys | 2.12.1/2.13.0 | **Latent.** The CLI passes the raw `.key`, so it is not reachable today. It becomes relevant because this design passes `PyJWK`, so ≥ 2.13 is required. |
| GHSA-fhv5-28vv-h8m8 / CVE-2026-48524 and GHSA-2gx3-rcp4-g85q / CVE-2026-101917: `kid` refresh amplification | 2.13.0 / 2.14.0 | **Partly.** 2 fetches per run. Moot once PyJWKClient is not used. |
| GHSA-42vr-xj54-vc7v / CVE-2026-101918: `RecursionError` in pre-verification parse | 2.15.0 | **Yes, low impact.** A crafted token gives "Unexpected internal error (RecursionError)" instead of a clean message. |
| GHSA-752w-5fwx-jx9f / CVE-2026-32597: unknown `crit` accepted | 2.12.0 | **Yes, for verification** (RFC 7515 §4.1.11). See the inspection note below. |
| GHSA-hxm8-2xgr-2p9m (non-canonical signatures), GHSA-w6j9-cwv2-h6wq (one bad RSA JWK aborts the whole set), GHSA-ffc3/p4g4/xgmm/pxh4 (HMAC/public-key confusion), GHSA-jwrc (is_pem_format ReDoS) | 2.13.0–2.14.0 | **No or negligible.** No HMAC (symmetric algorithms are not allowlisted), no revocation lists, no PEM input. Fixed anyway by the upgrade. |
| PYSEC-2025-183 / CVE-2025-45768 (weak key length; disputed, last_affected 2.10.1) | — | Addressed by `enforce_minimum_key_length` (D6). |
| GHSA-x33g (OKP x/d mismatch) | 2.15.0 | No. EdDSA is not allowlisted. |
| GHSA-75c5 / CVE-2024-53861 (iss partial match) | 2.10.1 | Already fixed in the locked version. |

**Recommendation:** `pyjwt[crypto]>=2.15.1`. This is the latest stable release (2026-09-28). It is the minimum version that clears every listed advisory, and 2.15.1 only adds tolerance for trailing `=` padding (AWS ALB tokens). It supports Python ≥ 3.9, so the `>=3.13` policy is unaffected.

Upgrade effects on existing guarantees (probed):
- Unknown `crit`, and a non-string `kid`, are rejected **even in inspection** (`get_unverified_header` validates them), so such tokens now fail with `Error: Invalid token`. This is rare in practice (D8).
- A non-string `iss` is rejected.
- A non-numeric `exp`/`nbf`/`iat` becomes a clean `DecodeError`/`InvalidIssuedAtError` instead of an internal `TypeError`. This is an improvement.
- Short RSA keys warn unless enforced (§7).
- All other existing tests pass unchanged, apart from the four transport-mock tests and `test_unavailable_jwks_endpoint`. Group 1 moves those tests onto the fake HTTPS connection *before* the upgrade (the fake sits below both `urlopen` and `build_opener`), so the upgrade commit needs no temporary xfail markers; any residual mock adjustment ships in the upgrade commit itself.

**cryptography 46.0.3.** The table lists every advisory whose affected range includes 46.0.3.

| Advisory | Fixed | Applies? |
|---|---|---|
| GHSA-537c-gmf6-5ccf: vulnerable OpenSSL bundled in wheels (CVSS 7.5, availability) | 48.0.1 | **Possibly.** Signature verification uses cryptography's bundled OpenSSL, while the TLS fetch uses Python's `ssl`. The advisory does not name the CVEs, so treat it as applicable. |
| GHSA-r6ph-v2qm-q3c2: SECT curve subgroup check | 46.0.5 | No. Only P-curves are used. |
| GHSA-p423-j2cm-9vmq: non-contiguous buffer overflow | 46.0.7 | No. Not reachable through PyJWT. |
| GHSA-m959, GHSA-jwv3, GHSA-m2h6: X.509 name constraints and path building | 46.0.6 / 49.0.0 | No. No X.509 verification. |
| GHSA-g6cj-pr64-35w5: PKCS#7 Bleichenbacher | 50.0.0 | No. |

**Recommendation:** run `uv lock --upgrade-package pyjwt --upgrade-package cryptography`, which resolves cryptography to 51.0.1 (latest, 2026-12-04). The minimum that clears every listed advisory is 50.0.0. 51.0.1 passed the full existing suite and mypy in the isolated experiment. cryptography stays transitive, so there is no new `Requires-Dist` and the `tool-packaging` requirement is unchanged. Note: end users installing with `uv tool`/`pipx` resolve fresh and receive current versions; the lock governs development and CI.

**Lock diff, measured in a clean `git archive` copy:**
- pyjwt 2.10.1 → 2.15.1;
- cryptography 46.0.3 → 51.0.1;
- cryptography 51 declares `cffi>=2.1.1` for Python ≥ 3.15, so uv adds a second `cffi` entry (2.1.1) with that marker and keeps 2.0.0 for Python < 3.15 (the resolution markers split accordingly);
- nothing else moves.

No unrestricted `uv lock --upgrade`. No new packages. No auditing tool.

### 10. Error handling

The `JwtDecodeError` / boundary / `JWT_DECODE_DEBUG` architecture is unchanged. The exit-code contract is unchanged: 0 for success, 1 for token, verification, network or runtime failures, 2 for usage errors.

| Category | Message (after `Error: `) | Exit |
|---|---|---|
| `--verify` and `--no-verify` together | `--verify and --no-verify cannot be used together. Use --verify --jwks URL to verify, or --no-verify (the default) to inspect.` | 2 |
| Verification options without `--verify` | `--aud, --iss require --verify. Add --verify --jwks URL, or remove them.` (the list adapts to the options given) | 2 |
| Blank option value | Click: `Invalid value for '--aud': must not be empty` | 2 |
| Unexpected extra arguments | `Got unexpected extra arguments (not shown). Pass at most one TOKEN argument, or use --file or standard input.` | 2 |
| Unknown option | `No such option (not shown).`, plus Click's suggestion of existing option names when it has one | 2 |
| `--file` cannot be opened | Click: `Invalid value for '--file': cannot open the file: <strerror>` | 2 |
| URL policy | `Invalid --jwks URL: <fixed reason from §6>` | 1 |
| Connection or HTTP status | `Could not retrieve the JWKS from the --jwks URL (connection failed, timed out or returned an HTTP error)` (unchanged) | 1 |
| Timeout or deadline | `Could not retrieve the JWKS: the request timed out` | 1 |
| TLS verification | `Could not retrieve the JWKS: the server's TLS certificate could not be verified` | 1 |
| Redirect | `Could not retrieve the JWKS: the --jwks URL responded with a redirect, which is not followed; use the final HTTPS URL` | 1 |
| Oversized | `Could not retrieve the JWKS: the response exceeds the 1 MiB limit` | 1 |
| Empty, non-UTF-8 or non-JSON body | `The JWKS response is not valid JSON` (unchanged) | 1 |
| Bad set or unloadable key | `The JWKS response does not contain a usable key set` (unchanged) | 1 |
| No match | `The JWKS does not provide a signing key matching the token's key ID (kid)` (unchanged) | 1 |
| Duplicate `kid` | `The JWKS contains more than one signing key with the token's key ID (kid)` | 1 |
| JWK `alg` ≠ token `alg` | `The JWKS key for the token's key ID (kid) is not valid for the token's algorithm` | 1 |
| Malformed, conflicting or mixed-purpose `use`/`key_ops` | `The JWKS key for the token's key ID (kid) has invalid key usage metadata (use or key_ops)` | 1 |
| Short RSA key | `The JWKS signing key is shorter than the 2048-bit minimum` | 1 |
| Algorithm not allowlisted | `The token's algorithm is not allowed for JWKS verification` (unchanged text, now also for `none` and before network) | 1 |
| Missing `kid` | `The token has no key ID (kid), which JWKS verification requires` | 1 |

**Classification:**
- A `URLError` whose `.reason` is `TimeoutError` → timeout.
- A `URLError` whose `.reason` is `ssl.SSLCertVerificationError` → TLS.
- Other `ssl.SSLError` and `OSError` → connection.
- `HTTPError` 3xx → redirect; other `HTTPError` → HTTP failure.
- A bare `TimeoutError` during reads → timeout.
- `http.client.HTTPException` → connection.

Classification is by type only, never by message text. Every `raise` uses `from exc`, so debug mode shows the cause, while the boundary prints only the fixed text. `RecursionError` is caught *only* around `json.loads` of the JWKS body. Anywhere else it is a defect and goes through the existing boundary.

Debug mode is unchanged. The README warns that tracebacks can contain tokens, URLs, query strings and response fragments.

### 11. Token input

Input sources and precedence are unchanged, and positional tokens are kept. `--file` and stdin use an unbounded `read()`. The impact is self-inflicted memory use (for example `--file /dev/zero`), with no confidentiality or integrity impact.

**Decision (D9, approved): deferred.** No change in this proposal. A follow-up could cap input at 1 MiB with a fixed message, which is a small compatibility change. The README lists this as a future consideration. The README examples switch to stdin with synthetic placeholders and state the process-listing and shell-history exposure of positional tokens.

### 12. Testing approach

- **Transport seam.** Tests monkeypatch `http.client.HTTPSConnection` (looked up at call time by `urllib.request.HTTPSHandler`) with a `FakeHTTPSConnection` subclass. Its `connect()` installs a fake socket whose `makefile()` serves canned raw HTTP bytes.
  - Real `http.client` parsing and the real urllib handler chain run, so redirects, `Content-Length`, chunked transfer, `IncompleteRead`, status handling and closing are exercised for real.
  - `connect()` can instead raise `TimeoutError`, `ssl.SSLCertVerificationError` or `ConnectionRefusedError`.
  - Each connection records the request line, host and headers, and whether its socket and response were closed. This gives request counts and the "no redirect target requested" assertion.
- **Network guard.** An autouse fixture in `test_jwt_decode.py` replaces `socket.getaddrinfo`, `socket.gethostbyname`, `socket.create_connection`, `socket.socket.connect` and `socket.socket.connect_ex` with functions that *record* the attempt and raise `OSError`. The fixture then asserts at teardown that nothing was recorded, so a test fails even when application error handling catches the `OSError` and exits normally. Raising alone is not enough: the CLI boundary would turn it into an expected failure, and failure-path tests would still pass. Because the fake connection never reaches the socket layer, any real network path, including one introduced by a future refactor, fails loudly. It is installed in group 1, before the dependency upgrade.
- **Proxy isolation.** The same fixture removes every `*_proxy`/`*_PROXY` environment variable (including `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY` and `NO_PROXY` in both cases), and replaces `urllib.request.getproxies` and `urllib.request.proxy_bypass` with their `*_environment` variants. This stops urllib from consulting the macOS system proxy configuration (`_scproxy`), so results never depend on the developer's machine. Proxy tests then set `HTTPS_PROXY`/`NO_PROXY` explicitly with `monkeypatch.setenv`.
- **Proxy tests.** With `HTTPS_PROXY=http://proxy.example.invalid:3128`, the fake records that it was constructed for the proxy host and port with a tunnel to the `--jwks` host and port, consumes a canned `CONNECT` reply (`HTTP/1.1 200 Connection established`) through the real `HTTPConnection._tunnel`, and records the TLS context (`verify_mode == CERT_REQUIRED`, `check_hostname`) and the `server_hostname` the real class would use (the `--jwks` host). Matching tests cover `NO_PROXY` (direct), a direct connection with no proxy, a proxy plus an `http://` URL (rejected, no connection), a proxy plus a redirect (not followed) and a proxy that refuses `CONNECT` (connection message).
- **Installed entry point (review correction R5).** The packaging tests run the installed `jwt-decode` with a test-only `sitecustomize.py` placed on `PYTHONPATH`. It replaces `socket.getaddrinfo`, `gethostbyname`, `create_connection` and `socket.connect`/`connect_ex` with functions that record the attempt and raise, replaces `urllib.request.getproxies` with the environment-only variant, and replaces `http.client.HTTPSConnection.connect` with one that records the host and installs a fake socket serving a canned JWKS response (or refusing the connection). The real urllib opener, `http.client` parsing, key selection and `jwt.decode` still run. Tests assert the recorded log: one connection to the `--jwks` host and no resolution. This replaces the manual smoke check at 7ca3a9c, which relied on a sandbox-blocked DNS lookup. Actual signature verification of a token signed with an in-memory RSA key is covered through the same mechanism, together with sentinel checks for the parse-time errors.
- The Phase 3 `sandbox-exec` offline run remains a final gate.
- Keys are generated in memory (RSA 2048, RSA 1024 for the short-key test, EC P-256). Hosts are `.invalid` or documentation addresses (192.0.2.0/24, 2001:db8::/32). Sentinels are unique strings.

### 13. Code organisation

Keep `src/jwt_util.py` as one module, estimated at roughly 300 → 500 lines, arranged in sections:
1. constants and messages;
2. option validation (callback plus check function);
3. URL validation;
4. transport (`_fetch_jwks`, `_read_limited`, error classification);
5. key selection and verification;
6. inspection and output (unchanged);
7. CLI.

The functions are module-level. The only class remains `JwtDecodeError`. There is no transport class or dependency injection. A second module would need `py-modules` and packaging-test changes for little gain.

**Owner decision:** keep the single module while it stays clear. Extracting the transport into a small private module (for example `src/_jwks_transport.py`) is pre-approved only if it grows into a substantial, independently testable unit (guideline: more than about 150 lines). If extracted: `jwt-decode = "jwt_util:cli"` is unchanged, `py-modules` and the packaging tests' expected file lists are updated, the mypy override covers the new module, wheel and sdist contents are re-verified, and no public API or class is added.

## Alternatives evaluated

| Alternative | Rejected because |
|---|---|
| Keep `PyJWKClient` 2.15.1 and only add URL validation | No size bound, no overall deadline, and `http` is allowed. The one-fetch behaviour depends on cooldown timing. |
| Subclass `PyJWKClient` and override `fetch_data` | Still needs our own bounded fetch. It adds a class and inherited cache and lock machinery that a one-shot CLI does not use. |
| `http.client.HTTPSConnection` directly | Equally small, but loses `HTTPS_PROXY`/`NO_PROXY` support, a silent regression for corporate networks. |
| Add `requests`/`httpx` | New dependency, and still needs streaming size enforcement. The standard library is sufficient. |
| `build_opener` with a no-redirect handler | `build_opener` still installs `FileHandler`, `FTPHandler`, `DataHandler` and `HTTPHandler`. An explicit `OpenerDirector` is smaller and allowlists by construction. |
| Keep Click's last-wins `--verify/--no-verify` | Owner decision D3: contradictory flags must be rejected, not silently resolved. |
| Detect both flags by inspecting `sys.argv` | Fragile (abbreviations, `--` handling, `CliRunner`) and explicitly excluded by the owner. Two independent Click flags are sufficient. |
| Usage error (exit 2) for bad URLs | Changes a specified exit status with little benefit (D2). |
| Block private and loopback IPs | No threat model support (§2), breaks internal-IdP use, and is bypassable through DNS. |
| Bind keys through the JWK's inferred `alg` (PyJWT default) | Breaks PS256/RS384/RS512 with `alg`-less RSA JWKs, a confirmed regression. |
| Accept the first duplicate `kid` (PyJWT behaviour) | Silent ambiguity (D4). |
| Own base64url/JSON inspection parser to keep `crit` tokens inspectable | Custom JOSE parsing, against the brief (D8). |
| A `--max-size`/`--timeout` flag | No demonstrated need. Constants suffice. |

## Risks / Trade-offs

- **[Risk] Scripts break on the new usage errors, the HTTPS requirement, redirect rejection or the stderr warning.** → These changes are intentional and documented in the README. Stdout is unchanged, so pipelines that parse stdout continue to work.
- **[Risk] An IdP serves its JWKS only through a redirect** (for example `/.well-known/jwks` → a CDN). → The message tells the user to use the final URL.
- **[Risk] A 5 s timeout is too tight on slow VPNs.** → It applies per operation, not as a total. It is a single constant that can be raised later if evidence appears.
- **[Risk] Duplicate-`kid` or `alg`-mismatch rejection breaks an unusual IdP.** → The failures are explicit and fail closed. D4 and D5 let the owner relax them.
- **[Risk] RSA-1024 keys are rejected.** → Such keys are below NIST minimums since 2013. D6.
- **[Risk] `crit` tokens are no longer inspectable after the upgrade.** → They are rare. Documented as a known limitation (D8).
- **[Risk] The fake connection drifts from real urllib internals.** → It subclasses the real `HTTPSConnection` and overrides only `connect`, and the socket guard catches any bypass.
- **[Risk] Rejecting mixed-purpose and unregistered `key_ops` breaks an IdP that publishes them.** → Such keys contradict RFC 7517 §4.3 guidance; the failure is explicit and the policy is a single function.
- **[Risk] DNS stalls are not bounded by the timeout.** → Documented. Handling it would need threads or async, which is disproportionate.
- **[Trade-off] An application-owned transport (about 80 lines) instead of PyJWKClient.** → This buys explicit limits and single-request semantics without monkeypatching the library.
- **[Trade-off] Platform.** → Verification will run on macOS arm64 only. No other OS is claimed.

## Migration Plan

This is a single branch, `feat/jwt-hardening`, landed as independently green commits per tasks.md, with no temporary skips or xfails. The already-completed `modernise-tooling` archive is its own earlier commit (`chore(openspec): archive modernise-tooling change`). To roll back, revert the branch. The lockfile change is a single commit together with the test-mock adjustments it needs.

**Commit order.** Planning artifacts; network guard and fake transport (tests only); dependency upgrade; inspection warning; option validation; URL policy; header checks and key selection; bounded transport; confidentiality tests; README; verification record. Header checks and key selection (group 6) land before the transport (group 7) so that each commit is green: group 6 still obtains the document from `PyJWKClient.fetch_data`, and group 7 replaces only that call.

## Owner decisions (approved 2026-12-24)

| ID | Decision | Outcome | Compatibility impact |
|---|---|---|---|
| D1 | Dependency targets | **Approved.** `pyjwt[crypto]>=2.15.1`; lock cryptography 51.0.1, kept transitive; accept the marker-scoped `cffi` 2.1.1 entry; no unrelated upgrades | Unknown `crit` no longer inspectable (D8); non-string `iss` rejected |
| D2 | Exit status of a rejected `--jwks` URL | **Approved.** Keep 1, with prefix `Invalid --jwks URL:` and a fixed reason | Message text gains a reason |
| D3 | `--verify --no-verify` together | **Changed by owner.** Reject in either order with a usage error (exit 2), using two independent Click flags and no `sys.argv` parsing; default inspection and explicit `--no-verify` unchanged | Invocations passing both flags fail; `--help` lists the flags separately |
| D4 | Duplicate `kid` among signing keys | **Approved.** Reject ambiguous matching signing keys; unrelated duplicates (other `kid`s, non-signing keys) do not block | IdPs that publish duplicate signing `kid`s fail |
| D5 | Key algorithm and usage metadata | **Approved, extended.** Application-owned allowlist; reject a declared `alg` mismatch; keep `alg`-less compatible keys. Also enforce `use`/`key_ops` (table in §7) | Mismatched or mislabelled keys fail; keys without these fields keep working |
| D6 | RSA keys < 2048 bits | **Approved.** Reject through PyJWT's `enforce_minimum_key_length` | Legacy 1024-bit keys fail |
| D7 | Token without `kid` | **Approved.** Reject missing, empty or non-string `kid` before any network access | Was rejected after 2 fetches with the no-key message |
| D8 | Tokens with unknown `crit` | **Approved.** Accept PyJWT's behaviour (rejected, also in inspection); documented | Such tokens cannot be inspected |
| D9 | Token input size limit | **Approved: deferred** to a follow-up (1 MiB cap suggested); documented as a future consideration | None now |
| D10 | Limits | **Approved.** 5 s per operation, 15 s response deadline (accurately documented, §8), 1 MiB, 1 request, no redirects, no retries | `http`/redirect users must adjust |
| D11 | Proxy variables | **Approved.** Honour `HTTPS_PROXY`/`NO_PROXY`; proxies cannot bypass URL policy, redirect restriction or TLS verification; tested with isolated mocks | None |

Not in scope and not implemented: making `exp`, `iss` or `aud` mandatory; `strict_aud`; configurable leeway; a private-IP block; any other new CLI feature.

## Review corrections (2026-12-24, after 7ca3a9c)

| ID | Finding | Correction |
|---|---|---|
| R1 | `{"use": "sig", "key_ops": ["verify", "encrypt"]}` was accepted | Single-purpose verification keys, with or without `use` (§7) |
| R2 | Click parse-time errors echoed extra arguments, `--file` paths and unknown option names | Command and `click.File` subclasses with fixed messages (§5, §10) |
| R3 | README verification example used `<…>` placeholders, unsafe to paste into a shell | Shell-safe `.invalid` example values |
| R4 | The verification report mentioned a non-existent `--leeway` option and implied DNS resolution was bounded by the socket timeout | The report states that the 5 s timeout covers connect (per address), TLS handshake, send and each read, and that DNS resolution has no timeout |
| R5 | The installed-command RS256 smoke check relied on a sandbox-blocked DNS lookup | Deterministic packaging tests with an injected offline transport (§12) |

No dependency, CLI feature or Git-utility change is part of these corrections.

## Open Questions

None.
