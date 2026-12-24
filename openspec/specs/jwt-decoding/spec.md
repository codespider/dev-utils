# jwt-decoding Specification

## Purpose

Defines the observable behaviour of the `jwt-decode` command: how a JSON Web Token is read, how its header and payload are printed, how timestamps are rendered, how optional JWKS signature verification works, and how errors, debug diagnostics and exit statuses are reported without disclosing secrets.

## Requirements

### Requirement: Command interface
The `jwt-decode` command SHALL accept an optional positional `TOKEN` and the options `--file PATH`, `--verify/--no-verify` (default `--no-verify`), `--jwks URL`, `--aud AUDIENCE`, a repeatable `--iss ISSUER` and `--raw/--pretty-time` (default `--pretty-time`). `-h` and `--help` SHALL print usage and exit 0.

#### Scenario: Help
- **WHEN** `jwt-decode --help` or `jwt-decode -h` is run
- **THEN** usage listing every option above is printed and the exit status is 0

### Requirement: Token input sources and precedence
The token SHALL be taken from the first available source in this order: a non-empty positional `TOKEN`; the file given by `--file`; piped standard input when stdin is not a terminal and is not blank. Leading and trailing whitespace SHALL be stripped from the token.

#### Scenario: Positional token
- **WHEN** `jwt-decode <token>` is run
- **THEN** that token is decoded

#### Scenario: Token from a file
- **GIVEN** a file containing a token followed by a newline
- **WHEN** `jwt-decode --file <path>` is run
- **THEN** the token is decoded without the trailing newline

#### Scenario: Token from piped standard input
- **WHEN** a token surrounded by whitespace and newlines is piped to `jwt-decode`
- **THEN** the stripped token is decoded

#### Scenario: Positional token takes precedence
- **GIVEN** a positional token, a `--file` containing a different token and different piped input
- **WHEN** `jwt-decode` is run
- **THEN** only the positional token is decoded

#### Scenario: File takes precedence over standard input
- **GIVEN** no positional token, a `--file` token and different piped input
- **WHEN** `jwt-decode` is run
- **THEN** only the file token is decoded

### Requirement: Missing input is a usage error
When no source provides input, the command SHALL fail with a usage error, exit status 2, and the message `TOKEN argument, --file, or stdin input is required`. A `--file` path that cannot be opened SHALL also be a usage error with exit status 2.

#### Scenario: No input at all
- **WHEN** `jwt-decode` is run with no argument, no `--file` and empty standard input
- **THEN** standard error contains the usage line and `TOKEN argument, --file, or stdin input is required`, and the exit status is 2

#### Scenario: Missing file
- **WHEN** `jwt-decode --file <nonexistent path>` is run
- **THEN** standard error reports that the `--file` value is invalid because the file does not exist, and the exit status is 2

### Requirement: Output format
On success the command SHALL print `=== Header ===`, the header as JSON, an empty line, `=== Payload ===` and the payload as JSON to standard output. JSON SHALL use a 2-space indent and sorted keys, with non-ASCII characters printed literally. Nested objects, arrays, `null`, booleans, numbers and custom claims SHALL be preserved.

#### Scenario: Header and payload rendering
- **WHEN** a token with header `{"typ": "JWT", "alg": "none"}` and payload `{"sub": "x", "admin": true, "n": 1.5, "nested": {"b": [1, null], "a": "Zoë ✓"}}` is decoded with `--raw`
- **THEN** standard output is exactly the two section titles, each followed by the corresponding JSON with sorted keys at every level and a 2-space indent, `Zoë ✓` unescaped, and the exit status is 0

### Requirement: Timestamp rendering
By default the claims `iat`, `exp`, `nbf` and `auth_time` SHALL be printed as `{"iso": <UTC ISO 8601 with +00:00>, "raw": <original value>}` when the value converts to an integer epoch time representable on the platform. Otherwise the value SHALL be printed unchanged. Other claims SHALL never be altered. `--raw` SHALL print every claim unchanged.

#### Scenario: Valid and zero timestamps
- **WHEN** a payload with `iat` 0 and `exp` 1700000000 is decoded
- **THEN** `iat` is printed with `iso` `1970-01-01T00:00:00+00:00` and `raw` 0, and `exp` with `iso` `2023-11-14T22:13:20+00:00` and `raw` 1700000000

#### Scenario: Numeric string timestamp
- **WHEN** a payload with `nbf` `"1700000000"` is decoded
- **THEN** `nbf` is printed with `iso` `2023-11-14T22:13:20+00:00` and `raw` `"1700000000"`

#### Scenario: Values that are not epoch times
- **WHEN** a payload whose `auth_time` is `null`, `"abc"`, `"1.5"` or a list is decoded
- **THEN** `auth_time` is printed exactly as given and the exit status is 0

#### Scenario: Out-of-range timestamp
- **WHEN** a payload with `exp` 10^20 is decoded
- **THEN** `exp` is printed exactly as given and the exit status is 0

#### Scenario: Unrelated claims are preserved
- **WHEN** a payload containing a custom claim `created` with value 0 is decoded
- **THEN** `created` is printed as `0`, not as a timestamp object

#### Scenario: Raw mode
- **WHEN** a payload with `exp` 5 is decoded with `--raw`
- **THEN** `exp` is printed as `5`

### Requirement: Inspection mode does not verify
Without `--verify`, the command SHALL decode the header and payload without verifying the signature or validating expiry, not-before, audience or issuer. It SHALL NOT perform any network access, JWKS retrieval or issuer discovery. Unsigned and expired tokens SHALL remain inspectable. A token whose header lists critical parameters (`crit`) that PyJWT does not support, or whose `kid` is not a string, SHALL be rejected with `Error: Invalid token` and exit status 1, in inspection as in verification.

#### Scenario: Unknown critical header is rejected
- **WHEN** a token whose header has `crit` `["x-unknown"]` is decoded without `--verify`
- **THEN** standard error is `Error: Invalid token`, standard output is empty and the exit status is 1

#### Scenario: Expired token is inspectable
- **WHEN** a signed token whose `exp` is in the past is decoded without `--verify`
- **THEN** its header and payload are printed and the exit status is 0

#### Scenario: Unsigned token is inspectable
- **WHEN** a token with `alg` `none` and an empty signature is decoded without `--verify`
- **THEN** its header and payload are printed and the exit status is 0

#### Scenario: Inspection performs no network access
- **GIVEN** any attempt to resolve a host name or open a network connection fails the test
- **WHEN** a token whose header contains `kid`, `jku` and `x5u` values is decoded without `--verify`
- **THEN** the exit status is 0 and no resolution or connection was attempted

### Requirement: JWKS signature verification
With `--verify`, the command SHALL require `--jwks`, and SHALL fail with a usage error and exit status 2 without it. It SHALL select the key matching the token's `kid` from the JWKS. It SHALL accept only the RS256, RS384, RS512, ES256, ES384, ES512, PS256, PS384 and PS512 algorithms. It SHALL validate expiry and not-before, the audience against `--aud`, and the issuer against any `--iss` value.

#### Scenario: Verification without a JWKS URL
- **WHEN** `jwt-decode --verify <token>` is run without `--jwks`
- **THEN** standard error contains `--jwks is required when using --verify` and the exit status is 2

#### Scenario: Successful verification
- **GIVEN** a JWKS containing the public key of a key pair and a token signed with that key using RS256, with a matching `kid`, a future `exp`, `aud` `a` and `iss` `https://issuer.example.invalid`
- **WHEN** `jwt-decode --verify --jwks <url> --aud a --iss https://issuer.example.invalid <token>` is run
- **THEN** the header and payload are printed, standard error is empty and the exit status is 0

#### Scenario: Other allowlisted algorithms with an RSA key that declares no algorithm
- **GIVEN** a JWKS RSA key with a matching `kid` and no `alg` member
- **WHEN** a valid token signed with that key using PS256 is verified
- **THEN** verification succeeds and the exit status is 0

#### Scenario: Expired token is rejected
- **WHEN** an otherwise valid token whose `exp` is in the past is verified
- **THEN** standard error is `Error: Signature has expired` and the exit status is 1

#### Scenario: Wrong audience is rejected
- **WHEN** a valid token with `aud` `a` is verified with `--aud b`
- **THEN** standard error starts with `Error: Invalid audience` and the exit status is 1

#### Scenario: Audience claim present but not expected
- **WHEN** a valid token with an `aud` claim is verified without `--aud`
- **THEN** standard error starts with `Error: Invalid audience`, advises passing `--aud`, and the exit status is 1

#### Scenario: Wrong issuer is rejected
- **WHEN** a valid token is verified with an `--iss` value that differs from its `iss` claim
- **THEN** standard error starts with `Error: Invalid issuer` and the exit status is 1

#### Scenario: Unsigned or unknown-key token is rejected
- **WHEN** a token with `alg` `none`, or a token whose `kid` is absent from the JWKS, is verified
- **THEN** standard error is a single `Error:` line, saying that the algorithm is not allowed for the unsigned token and that no JWKS signing key matches the token's key ID for the unknown key, and the exit status is 1

### Requirement: Expected failures use fixed sanitised messages
Expected failures SHALL each produce one `Error: <message>` line on standard error and nothing on standard output, with exit status 1 and no traceback. They include undecodable input, malformed tokens, rejected `--jwks` URLs, failed JWKS retrieval, invalid JWKS responses, rejected token headers and failed verification. The message SHALL be fixed text chosen by failure category, never text taken from a third-party exception.

#### Scenario: Malformed token
- **WHEN** `jwt-decode abc`, `jwt-decode not.a.jwt` or `jwt-decode "   "` is run
- **THEN** standard error is a single line starting with `Error: Malformed token`, and the exit status is 1

#### Scenario: Undecodable input
- **WHEN** `jwt-decode --file <path>` is run on a file that is not valid UTF-8
- **THEN** standard error is a single line starting with `Error:` saying the input is not valid UTF-8, and the exit status is 1

#### Scenario: Invalid JWKS URL
- **WHEN** a token is verified with a `--jwks` value that is not an acceptable URL, such as `notaurl` or a URL with a non-numeric port
- **THEN** standard error is a single line starting with `Error: Invalid --jwks URL`, and the exit status is 1

#### Scenario: Unavailable JWKS endpoint
- **WHEN** a token is verified and retrieving the JWKS fails with a connection error, an HTTP error status, a timeout, a TLS verification failure, a redirect or an oversized response
- **THEN** standard error is a single line starting with `Error: Could not retrieve the JWKS`, and the exit status is 1

#### Scenario: Malformed JWKS response
- **WHEN** a token is verified and the JWKS response is empty, is not UTF-8, is not JSON, is JSON that is not a key set, or its matching key cannot be loaded
- **THEN** standard error is a single line starting with `Error:` that names the JWKS response as the problem and does not include any of the response content, and the exit status is 1

### Requirement: Error output does not disclose secrets
On any failure, standard output and standard error SHALL NOT contain any of the following:
- the token or its segments;
- decoded claim values;
- the `--jwks` URL or any part of it;
- values supplied to `--aud` or `--iss`;
- other command-line values, including unexpected extra arguments, unknown option names and `--file` paths;
- authorization headers;
- JWKS response content or key material;
- text from third-party exception messages.

#### Scenario: Sentinel in JWKS URL credentials and query
- **WHEN** verification fails for `--jwks` values that embed a sentinel string as a URL password, as a query parameter value, or as a scheme-less value
- **THEN** the sentinel appears in neither standard output nor standard error

#### Scenario: Sentinel in third-party exception messages
- **GIVEN** JWKS retrieval or verification mocked to raise, for each expected exception category, an exception whose message, or whose chained cause, contains a sentinel string
- **WHEN** `jwt-decode --verify --jwks <url> <token>` is run
- **THEN** the sentinel appears in neither standard output nor standard error, and the exit status is 1

#### Scenario: Sentinel in JWKS response content
- **GIVEN** a JWKS response whose keys are invalid and contain a sentinel string
- **WHEN** a token is verified against it
- **THEN** the sentinel appears in neither standard output nor standard error

#### Scenario: Token is not echoed on failure
- **WHEN** a malformed, expired or wrongly signed token fails to decode or verify
- **THEN** standard error does not contain the token, its header segment or its signature segment

#### Scenario: Option values are not echoed
- **WHEN** a usage error or verification failure occurs with sentinel values supplied to `--aud`, `--iss` and `--jwks`
- **THEN** none of the sentinels appears in standard output or standard error

### Requirement: Unexpected errors are visible but sanitised
Application functions SHALL propagate exceptions that are not expected failures. At the command boundary, such an exception SHALL be reported as `Error: Unexpected internal error (<exception type name>)`, followed by a hint to set `JWT_DECODE_DEBUG=1`, with exit status 1 and without its message, traceback or chained exceptions.

#### Scenario: Internal defect at the command boundary
- **GIVEN** a decoding step that raises a `RuntimeError` whose message contains a sentinel string
- **WHEN** `jwt-decode <token>` is run without `JWT_DECODE_DEBUG`
- **THEN** standard error names `RuntimeError` and `JWT_DECODE_DEBUG`, does not contain the sentinel or a traceback, and the exit status is 1

#### Scenario: Internal defect propagates from application functions
- **WHEN** an application function such as the unverified decoder is called directly and an unexpected exception occurs inside it
- **THEN** the original exception propagates to the caller unchanged

### Requirement: Opt-in debug diagnostics
When the environment variable `JWT_DECODE_DEBUG` is set to `1`, an unexpected error SHALL propagate with its full traceback, and an expected failure SHALL additionally print the traceback of the underlying exception. Without that variable, no traceback SHALL be printed. Documentation SHALL warn that debug output may contain sensitive data.

#### Scenario: Debug re-raises unexpected errors
- **GIVEN** a decoding step that raises a `RuntimeError`
- **WHEN** `jwt-decode <token>` is run with `JWT_DECODE_DEBUG=1`
- **THEN** the `RuntimeError` propagates out of the command

#### Scenario: Debug shows the cause of an expected failure
- **WHEN** a malformed token is decoded with `JWT_DECODE_DEBUG=1`
- **THEN** standard error contains a traceback naming the underlying PyJWT exception, followed by the sanitised `Error: Malformed token` line, and the exit status is 1

### Requirement: Exit statuses
The command SHALL exit 0 on success, 2 for usage errors, and 1 for every other failure. That includes expected decoding, verification, JWKS or input failures, and unexpected internal errors reported at the boundary.

#### Scenario: Exit status summary
- **WHEN** the command succeeds, fails verification, or is invoked without any token input
- **THEN** the exit statuses are 0, 1 and 2 respectively

### Requirement: Command-line parsing errors do not disclose values
Usage errors detected while the command line is parsed SHALL be reported through supported Click extension points, with exit status 2 and no argument or option value in standard output or standard error. Messages SHALL keep the option name and an actionable reason. Successful invocations, existing usage messages that contain no values and the `JWT_DECODE_DEBUG` behaviour SHALL be unchanged. The command line SHALL NOT be parsed manually.

#### Scenario: Unexpected extra arguments
- **WHEN** `jwt-decode` is run with a sentinel as a second positional argument
- **THEN** standard error says that unexpected extra arguments were given and how to pass a token, without the sentinel, standard output is empty and the exit status is 2

#### Scenario: Token file cannot be opened
- **WHEN** `--file` names a missing file, a directory or an unreadable file whose path contains a sentinel
- **THEN** standard error is `Error: Invalid value for '--file': cannot open the file: <operating-system reason>`, without the path, and the exit status is 2

#### Scenario: Unknown option
- **WHEN** an unknown option containing a sentinel is given, as a long, short or `--name=value` option
- **THEN** standard error says that no such option exists and may suggest existing option names, without the sentinel, and the exit status is 2

#### Scenario: Option misuse
- **WHEN** a flag is given a value with `=` or a value option has no value, with a sentinel elsewhere on the command line
- **THEN** the usage error names only the option, and the exit status is 2

#### Scenario: Installed entry point
- **WHEN** the installed `jwt-decode` command is run with these invocations
- **THEN** its standard output and standard error match the in-process results and contain no sentinel

### Requirement: Inspection warning
After every successful inspection, the command SHALL write exactly one line to standard error: `WARNING: Signature not verified. Do not trust these claims.` The line SHALL contain no terminal control sequences, and no option SHALL suppress it. It SHALL NOT be written when the command fails, when help is shown, or after successful verification. Standard output SHALL be unchanged by the warning.

#### Scenario: Default inspection warns once
- **WHEN** `jwt-decode <token>` succeeds
- **THEN** standard error is exactly the warning line followed by a newline, standard output is the unchanged header and payload rendering, and the exit status is 0

#### Scenario: Explicit no-verify, file, stdin and raw inspection warn once
- **WHEN** a token is inspected with `--no-verify`, `--file`, piped standard input or `--raw`
- **THEN** standard error contains the warning exactly once and standard output is unchanged

#### Scenario: Failed inspection does not warn
- **WHEN** inspection fails for a malformed token or missing input
- **THEN** standard error does not contain the warning

#### Scenario: Help does not warn
- **WHEN** `jwt-decode --help` is run
- **THEN** standard error does not contain the warning

### Requirement: Verification-only options require verification
`--jwks`, `--aud` and `--iss` SHALL be accepted only with `--verify`. Otherwise the command SHALL fail with a usage error and exit status 2, before reading any token input, decoding or network access. The message SHALL name the offending options and say to add `--verify --jwks URL` or remove them. Inspection SHALL remain the default, and `--no-verify` SHALL remain accepted as an explicit request for inspection.

#### Scenario: Default and explicit inspection
- **WHEN** `jwt-decode <token>` or `jwt-decode --no-verify <token>` is run with a well-formed token
- **THEN** the token is inspected and the exit status is 0

#### Scenario: Audience without verification
- **WHEN** `jwt-decode --aud example <token>` is run
- **THEN** standard error names `--aud` and `--verify`, the exit status is 2 and standard output is empty

#### Scenario: Issuer or JWKS URL without verification
- **WHEN** `jwt-decode --iss example <token>` or `jwt-decode --jwks https://jwks.example.invalid/keys <token>` is run
- **THEN** standard error names the offending option and `--verify`, and the exit status is 2

#### Scenario: Explicit no-verify with verification options
- **WHEN** `jwt-decode --no-verify --aud example <token>` or `jwt-decode --no-verify --jwks <url> <token>` is run
- **THEN** the exit status is 2

#### Scenario: Rejected before input is read
- **GIVEN** standard input that records whether it was read
- **WHEN** `jwt-decode --aud a` is run with piped input
- **THEN** the exit status is 2 and standard input was not read

### Requirement: Conflicting verification flags are rejected
`--verify` and `--no-verify` SHALL be independent flags. Giving both in one invocation, in either order and regardless of other options, SHALL fail with a usage error and exit status 2, before reading any token input, decoding or network access. The message SHALL name both flags and say how to choose between verification and inspection. The command SHALL NOT parse `sys.argv` itself.

#### Scenario: Both flags, either order
- **WHEN** `jwt-decode --verify --no-verify <token>` or `jwt-decode --no-verify --verify --jwks <url> <token>` is run
- **THEN** standard error names `--verify` and `--no-verify`, standard output is empty, no input is read, no network access is attempted, and the exit status is 2

#### Scenario: Both flags with verification options
- **WHEN** `jwt-decode --verify --no-verify --aud a <token>` is run
- **THEN** standard error reports the flag conflict and the exit status is 2

#### Scenario: Help lists both flags
- **WHEN** `jwt-decode --help` is run
- **THEN** both `--verify` and `--no-verify` are listed

### Requirement: Verification option values must not be blank
Empty or whitespace-only values for `--jwks`, `--aud` or any `--iss` SHALL be usage errors with exit status 2 that name the option without echoing the value. Repeated `--iss` values SHALL remain supported, and a token SHALL be accepted if its `iss` equals any of them exactly.

#### Scenario: Blank values
- **WHEN** `--aud ""`, `--aud "  "`, `--jwks ""` or a blank `--iss` is passed together with `--verify`
- **THEN** standard error names the option, and the exit status is 2

#### Scenario: Several trusted issuers
- **WHEN** a valid token is verified with two `--iss` values, one of which equals its `iss` claim exactly
- **THEN** verification succeeds

#### Scenario: Issuer prefix is not a match
- **WHEN** a valid token with `iss` `https://issuer.example.invalid` is verified with `--iss https://issuer.example`
- **THEN** standard error starts with `Error: Invalid issuer` and the exit status is 1

### Requirement: JWKS URL policy
`--jwks` SHALL be an absolute `https` URL with a host name, an IPv4 address or a bracketed IPv6 address, and optionally a valid port, path and query. These SHALL be rejected with `Error: Invalid --jwks URL: <fixed reason>` and exit status 1, before any token input is read:
- other schemes;
- missing hosts;
- user information;
- fragments;
- malformed ports;
- IPv6 zone identifiers;
- control, whitespace, backslash or non-ASCII characters.

#### Scenario: Accepted URLs
- **WHEN** `--jwks` is `https://jwks.example.invalid/keys`, `https://jwks.example.invalid:8443/keys?tenant=t`, `https://192.0.2.1/keys` or `https://[2001:db8::1]/keys`
- **THEN** the URL passes validation and is the only URL requested

#### Scenario: Unsupported schemes
- **WHEN** `--jwks` uses `http`, `file`, `ftp` or `data`, or has no scheme
- **THEN** standard error starts with `Error: Invalid --jwks URL` and says that only `https://` URLs are supported, no connection is attempted and the exit status is 1

#### Scenario: Ambiguous or unsafe URLs
- **WHEN** `--jwks` has no host, embeds a user name or password, has a fragment, has an empty, non-numeric, zero or out-of-range port, uses an unbracketed or zoned IPv6 address, or contains a control character, space or backslash
- **THEN** standard error starts with `Error: Invalid --jwks URL`, does not contain the URL or any part of it, no connection is attempted and the exit status is 1

### Requirement: Secure JWKS transport
JWKS retrieval SHALL use HTTPS with certificate and host-name verification always enabled, and SHALL NOT fall back to another scheme or to a local file. It SHALL send no credentials. It SHALL NOT follow redirects, including HTTPS-to-HTTPS redirects. It SHALL NOT change process-wide network settings.

#### Scenario: TLS verification failure
- **WHEN** the JWKS host presents a certificate that does not verify
- **THEN** standard error starts with `Error: Could not retrieve the JWKS` and identifies certificate verification as the cause, and the exit status is 1

#### Scenario: Redirect is not followed
- **WHEN** the JWKS endpoint answers with a 301, 302, 303, 307 or 308 redirect to any URL
- **THEN** no request is made to the redirect target, standard error starts with `Error: Could not retrieve the JWKS` and says that redirects are not followed, and the exit status is 1

#### Scenario: HTTP error status
- **WHEN** the JWKS endpoint answers with a status other than 200
- **THEN** standard error starts with `Error: Could not retrieve the JWKS`, does not contain the response body, and the exit status is 1

### Requirement: JWKS proxy support
Proxy settings from `HTTPS_PROXY` and `NO_PROXY` SHALL continue to be honoured. A proxied request SHALL be tunnelled with `CONNECT` to the `--jwks` host, with TLS certificate and host-name verification against that host. A proxy SHALL NOT bypass the URL policy, the redirect restriction or TLS verification.

#### Scenario: Proxy is honoured through a verified tunnel
- **GIVEN** `HTTPS_PROXY` names a proxy
- **WHEN** a token is verified with an accepted `--jwks` URL
- **THEN** the connection is made to the proxy, a `CONNECT` tunnel is requested to the `--jwks` host and port, TLS is configured to verify that host's certificate, and exactly one JWKS request is made

#### Scenario: NO_PROXY is honoured
- **GIVEN** `HTTPS_PROXY` names a proxy and `NO_PROXY` matches the `--jwks` host
- **WHEN** a token is verified
- **THEN** the connection is made directly to the `--jwks` host with TLS verification enabled

#### Scenario: Proxy does not weaken the URL policy or redirect restriction
- **GIVEN** `HTTPS_PROXY` names a proxy
- **WHEN** `--jwks` is an `http://` URL, or the JWKS endpoint answers through the proxy with a redirect
- **THEN** the URL is rejected before any connection, or the redirect is not followed, exactly as without a proxy

### Requirement: Bounded JWKS retrieval
Each verification SHALL make at most one JWKS request, with no automatic retry or refresh. Each blocking socket operation (connect, TLS handshake, send or receive) SHALL time out after 5 seconds. A response body larger than 1 MiB SHALL be rejected while reading, whether `Content-Length` is absent, accurate or wrong. The response SHALL be closed on every path.

#### Scenario: Unknown kid causes one request
- **WHEN** a token whose `kid` is not in the JWKS is verified
- **THEN** exactly one request is made and the command fails with the no-matching-key message

#### Scenario: Timeout
- **WHEN** connecting or reading times out
- **THEN** standard error starts with `Error: Could not retrieve the JWKS` and identifies a timeout, and the exit status is 1

#### Scenario: Oversized response
- **WHEN** the body exceeds 1 MiB, whether `Content-Length` declares the size, is missing, or understates it
- **THEN** reading stops after at most 1 MiB plus one read, standard error starts with `Error: Could not retrieve the JWKS` and names the 1 MiB limit, the response is closed and the exit status is 1

#### Scenario: Response closed on every outcome
- **WHEN** retrieval succeeds, or fails for an HTTP status, a redirect, an oversized body, invalid UTF-8 or invalid JSON
- **THEN** the response object has been closed

### Requirement: JWKS response deadline
A 15-second response deadline, measured from the start of the request, SHALL be checked once the response headers have been received and before each read of the body. When it has passed, retrieval SHALL stop and fail with the timeout message. The deadline is not a strict end-to-end limit: host-name resolution, the reception of response headers and the blocking operation in progress when it expires are not interrupted by it.

#### Scenario: Deadline passes during the body
- **WHEN** the response deadline passes while the body is still being received
- **THEN** no further read is started, standard error starts with `Error: Could not retrieve the JWKS` and identifies a timeout, the response is closed and the exit status is 1

#### Scenario: Deadline passes before the body
- **WHEN** the response deadline has already passed when the response headers have been received
- **THEN** the body is not read and the command fails with the timeout message

### Requirement: Token header checks before key retrieval
In verification mode, the token header SHALL be checked before the JWKS is requested. The token's `alg` SHALL be in the supported algorithm list, so `none`, symmetric and unknown algorithms are rejected. The token SHALL have a non-empty string `kid`. Header values such as `jku`, `x5u`, `jwk` and `x5c` SHALL NOT be used to locate or supply keys.

#### Scenario: Unsigned or symmetric token
- **WHEN** a token with `alg` `none` or `HS256` is verified
- **THEN** standard error is `Error: The token's algorithm is not allowed for JWKS verification`, no JWKS request is made and the exit status is 1

#### Scenario: Token without a key ID
- **WHEN** a token without a `kid`, or with an empty `kid`, is verified
- **THEN** standard error is a single `Error:` line saying JWKS verification requires a key ID, no JWKS request is made and the exit status is 1

#### Scenario: Token with a non-string key ID
- **WHEN** a token whose `kid` is not a string is verified or inspected
- **THEN** PyJWT's header validation rejects it, standard error is `Error: Invalid token`, no JWKS request is made and the exit status is 1

#### Scenario: Token-supplied key locations are ignored
- **WHEN** a token whose header contains `jku` and `x5u` URLs is verified with `--jwks <url>`
- **THEN** the only URL requested is the `--jwks` URL

### Requirement: JWK key usage metadata
For each JWKS member whose `kid` equals the token's `kid`, the optional `use` and `key_ops` members SHALL be checked (RFC 7517 sections 4.2 and 4.3). When present, `use` SHALL be a string and `key_ops` an array of distinct strings. The key is a signing key when `use` is `sig` or `key_ops` contains `verify`, or when neither is present. When both are present they SHALL agree. Malformed or conflicting metadata on a matching member SHALL fail verification with a fixed key-usage message.

#### Scenario: Valid key usage metadata
- **WHEN** the matching key has `use` `sig`, `key_ops` `["verify"]` or `["sign", "verify"]`, `use` `sig` with either of these `key_ops`, or neither member
- **THEN** verification succeeds

#### Scenario: Non-signing key is not used
- **WHEN** the only key with the token's `kid` has `use` `enc`, or `key_ops` without `verify`
- **THEN** standard error is the no-matching-key message and the exit status is 1

#### Scenario: Malformed key usage metadata
- **WHEN** the matching key has a non-string `use`, or a `key_ops` that is not an array, contains a non-string or contains duplicates
- **THEN** standard error is a single `Error:` line saying the key's usage metadata is invalid, and the exit status is 1

#### Scenario: Conflicting key usage metadata
- **WHEN** the matching key has `use` `sig` with `key_ops` lacking `verify`, or `use` `enc` with `key_ops` containing `verify`
- **THEN** standard error is a single `Error:` line saying the key's usage metadata is invalid, and the exit status is 1

### Requirement: Verification keys are single-purpose
A matching JWKS member whose `key_ops` contains `verify` SHALL contain no operation other than `sign` and `verify`, whether or not `use` is present (RFC 7517 section 4.3: unrelated operations SHOULD NOT be combined). Any other value, including encryption, decryption, key-wrapping, key-agreement and unregistered operations, SHALL fail verification with the fixed key-usage message. Members with other `kid` values SHALL NOT be examined.

#### Scenario: Signature key with contradictory operations
- **WHEN** the matching key has `use` `sig` and `key_ops` containing `verify` together with `encrypt`, `decrypt`, `wrapKey`, `unwrapKey`, `deriveKey` or `deriveBits`
- **THEN** standard error is the key-usage message and the exit status is 1

#### Scenario: Mixed-purpose operations without use
- **WHEN** the matching key has no `use` and `key_ops` containing `verify` together with any operation other than `sign`
- **THEN** standard error is the key-usage message and the exit status is 1

#### Scenario: Mixed-purpose unrelated key
- **GIVEN** a key with another `kid` whose `key_ops` is `["verify", "encrypt"]`
- **WHEN** a token is verified against the single valid key with its own `kid`
- **THEN** verification succeeds

### Requirement: Signing key selection
The key SHALL be the single JWKS signing key whose `kid` equals the token's `kid`; other members SHALL be ignored. No match SHALL fail with the no-matching-key message, and several with a fixed ambiguity message. A key whose declared `alg` differs from the token's SHALL be rejected; a key without `alg` is accepted for any compatible supported algorithm. The key SHALL be bound to the token's algorithm. RSA keys shorter than 2048 bits SHALL be rejected.

#### Scenario: Duplicate key IDs
- **WHEN** the JWKS contains two signing keys with the token's `kid`
- **THEN** standard error is a single `Error:` line saying the key ID is ambiguous, and the exit status is 1

#### Scenario: Unrelated duplicate identifiers do not block verification
- **WHEN** the JWKS contains one signing key with the token's `kid`, plus an encryption key (`use` `enc`) with the same `kid` and two keys sharing a different `kid`
- **THEN** verification succeeds with the signing key

#### Scenario: Malformed unrelated key does not block verification
- **WHEN** the JWKS contains a malformed key with another `kid` next to a valid matching key
- **THEN** verification succeeds

#### Scenario: Declared key algorithm differs
- **WHEN** the matching key declares `alg` `RS256` and the token uses PS256
- **THEN** standard error is a single `Error:` line saying the key is not valid for the token's algorithm, and the exit status is 1

#### Scenario: Key type does not fit the algorithm
- **WHEN** the matching key is an RSA key and the token uses ES256
- **THEN** verification fails with a single `Error:` line and exit status 1

#### Scenario: Short RSA key
- **WHEN** the matching key is a 1024-bit RSA key and the token is otherwise valid
- **THEN** standard error is a single `Error:` line naming the 2048-bit minimum, and the exit status is 1

### Requirement: Registered claim validation
Verification SHALL apply these registered-claim rules:
- `exp` and `nbf`, when present, SHALL be enforced with no leeway, and an `iat` in the future SHALL be rejected.
- `aud` SHALL match `--aud` when given. A token carrying `aud` without `--aud` SHALL be rejected.
- `iss` SHALL be a string equal to one `--iss` value when any is given.
- `sub` and `jti`, when present, SHALL be strings.

No other claim SHALL be mandatory.

#### Scenario: Not yet valid
- **WHEN** a token whose `nbf` or `iat` is in the future is verified
- **THEN** standard error is `Error: The token is not yet valid (nbf or iat is in the future)` and the exit status is 1

#### Scenario: Claims required by supplied options
- **WHEN** a token without `aud` is verified with `--aud a`, or a token without `iss` is verified with `--iss x`
- **THEN** standard error names the missing claim and the exit status is 1

#### Scenario: Optional claims stay optional
- **WHEN** a validly signed token with no `exp`, `iss`, `aud`, `sub` or `jti` is verified without `--aud` or `--iss`
- **THEN** verification succeeds

### Requirement: Failed verification never falls back to inspection
When `--verify` is given and verification fails at any stage, the command SHALL print nothing to standard output, SHALL NOT print the inspection warning and SHALL exit 1.

#### Scenario: Failure produces no decoded output
- **WHEN** verification fails for an invalid signature, an unreachable JWKS endpoint or an unknown key
- **THEN** standard output is empty, standard error contains no claim values and no inspection warning, and the exit status is 1
