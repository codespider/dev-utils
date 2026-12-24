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
Without `--verify`, the command SHALL decode the header and payload without verifying the signature or validating expiry, not-before, audience or issuer, and SHALL NOT perform any network access. `--jwks`, `--aud` and `--iss` SHALL have no effect in this mode.

#### Scenario: Expired token is inspectable
- **WHEN** a signed token whose `exp` is in the past is decoded without `--verify`
- **THEN** its header and payload are printed and the exit status is 0

#### Scenario: Unsigned token is inspectable
- **WHEN** a token with `alg` `none` and an empty signature is decoded without `--verify`
- **THEN** its header and payload are printed and the exit status is 0

### Requirement: JWKS signature verification
With `--verify`, the command SHALL require `--jwks`, and SHALL fail with a usage error and exit status 2 without it. It SHALL select the key matching the token's `kid` from the JWKS. It SHALL accept only the RS256, RS384, RS512, ES256, ES384, ES512, PS256, PS384 and PS512 algorithms. It SHALL validate expiry and not-before, the audience against `--aud`, and the issuer against any `--iss` value.

#### Scenario: Verification without a JWKS URL
- **WHEN** `jwt-decode --verify <token>` is run without `--jwks`
- **THEN** standard error contains `--jwks is required when using --verify` and the exit status is 2

#### Scenario: Successful verification
- **GIVEN** a JWKS containing the public key of a key pair and a token signed with that key using RS256, with a matching `kid`, a future `exp`, `aud` `a` and `iss` `https://issuer.example.invalid`
- **WHEN** `jwt-decode --verify --jwks <url> --aud a --iss https://issuer.example.invalid <token>` is run
- **THEN** the header and payload are printed and the exit status is 0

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
- **THEN** standard error is a single `Error:` line saying that no JWKS signing key matches the token, and the exit status is 1

### Requirement: Expected failures use fixed sanitised messages
Expected failures (undecodable input, malformed tokens, invalid or unreachable JWKS URLs, invalid JWKS responses, and failed verification) SHALL each produce one `Error: <message>` line on standard error and nothing on standard output, with exit status 1 and no traceback. The message SHALL be fixed text chosen by failure category, never text taken from a third-party exception.

#### Scenario: Malformed token
- **WHEN** `jwt-decode abc`, `jwt-decode not.a.jwt` or `jwt-decode "   "` is run
- **THEN** standard error is a single line starting with `Error: Malformed token`, and the exit status is 1

#### Scenario: Undecodable input
- **WHEN** `jwt-decode --file <path>` is run on a file that is not valid UTF-8
- **THEN** standard error is a single line starting with `Error:` saying the input is not valid UTF-8, and the exit status is 1

#### Scenario: Invalid JWKS URL
- **WHEN** a token is verified with a `--jwks` value that is not a usable URL, such as `notaurl` or a URL with a non-numeric port
- **THEN** standard error is exactly `Error: Invalid --jwks URL`, and the exit status is 1

#### Scenario: Unavailable JWKS endpoint
- **WHEN** a token is verified and retrieving the JWKS fails with a connection error, an HTTP error status or a timeout
- **THEN** standard error is a single line starting with `Error: Could not retrieve the JWKS`, and the exit status is 1

#### Scenario: Malformed JWKS response
- **WHEN** a token is verified and the JWKS response is not JSON, is JSON that is not a key set, or contains keys that cannot be loaded
- **THEN** standard error is a single line starting with `Error:` that names the JWKS response as the problem and does not include any of the response content, and the exit status is 1

### Requirement: Error output does not disclose secrets
On any failure, standard output and standard error SHALL NOT contain the token or its segments, credentials or query parameters from the `--jwks` URL, authorization headers, JWKS response content, or text from third-party exception messages.

#### Scenario: Sentinel in JWKS URL credentials and query
- **WHEN** verification fails for `--jwks` values that embed a sentinel string as a URL password, as a query parameter value, or as a scheme-less value
- **THEN** the sentinel appears in neither standard output nor standard error

#### Scenario: Sentinel in third-party exception messages
- **GIVEN** JWKS retrieval or verification mocked to raise, for each expected exception category, an exception whose message contains a sentinel string
- **WHEN** `jwt-decode --verify --jwks <url> <token>` is run
- **THEN** the sentinel appears in neither standard output nor standard error, and the exit status is 1

#### Scenario: Sentinel in JWKS response content
- **GIVEN** a JWKS response whose keys are invalid and contain a sentinel string
- **WHEN** a token is verified against it
- **THEN** the sentinel appears in neither standard output nor standard error

#### Scenario: Token is not echoed on failure
- **WHEN** a malformed, expired or wrongly signed token fails to decode or verify
- **THEN** standard error does not contain the token, its header segment or its signature segment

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
