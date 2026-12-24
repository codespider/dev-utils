# JWT decoder: `jwt-decode`

[← Back to the README](../README.md)

`jwt-decode` prints the header and claims of a JSON Web Token, with readable
timestamps. With `--verify`, it also verifies the token's signature against a
JSON Web Key Set (JWKS) fetched over HTTPS and validates its claims.

Use inspection to see what a token contains while debugging. Use verification
when you need to know whether a token was really issued by a specific
identity provider, for a specific audience.

## Inspection, verification and authorisation

These are different questions, and `jwt-decode` answers only the first two:

| | Answers | How |
|---|---|---|
| **Inspection** (default) | What does the token say? | Decodes it; checks nothing |
| **Signature verification** (`--verify --jwks URL`) | Was it signed by a key in this JWKS? | Verifies the signature with the matching key |
| **Claim validation** (with `--verify`) | Is it within its validity period, and for the audience and issuer I expect? | Checks `exp`, `nbf`, `iat`, and `aud` and `iss` when given |
| **Application authorisation** | Should this caller be allowed to do this? | Not answered; that depends on your application's rules |

## Usage

```bash
# Inspect, reading the token from a file or standard input
jwt-decode --file token.jwt
jwt-decode < token.jwt
printf '%s' "$TOKEN" | jwt-decode
jwt-decode --raw --file token.jwt          # raw epoch values, no ISO times

# Verify against a JWKS
jwt-decode --verify --file token.jwt \
  --jwks https://idp.example.invalid/.well-known/jwks.json \
  --aud my-api \
  --iss https://idp.example.invalid/
```

The JWKS URL, audience and issuer above are example values; `.invalid`
domains never resolve.

## Token input

The token is taken from the first available source:

1. a positional `TOKEN` argument;
2. the file given by `--file`;
3. standard input, when it is not a terminal and not blank.

Leading and trailing whitespace is removed. If no source provides a token,
the command fails with a usage error.

**Prefer a file or standard input for real tokens.** A token passed as an
argument can end up in your shell history and is visible to other local
users in process listings. Note that `printf '%s' "$TOKEN"` avoids the
process listing, but assigning `TOKEN=…` interactively still records the
token in your history; reading it from a file or the clipboard does not.

## Inspection

Without `--verify`, `jwt-decode` decodes and prints the header and payload
without checking the signature, expiry, audience or issuer, and without any
network access. Expired and unsigned tokens are shown. Every successful
inspection ends with this line on standard error:

```text
WARNING: Signature not verified. Do not trust these claims.
```

Tokens whose header has unknown critical parameters (`crit`) or a `kid` that
is not a string are rejected as `Error: Invalid token`, even for inspection.

## Verification

With `--verify --jwks URL`, the token is accepted only if:

- its signature verifies with a key from the JWKS at that HTTPS URL; and
- its `exp`, `nbf` and `iat` claims (when present) are valid, and its `aud`
  and `iss` claims match `--aud` and `--iss` (when given).

Only then is it printed, without the warning. Any failure prints an error
and never falls back to inspection.

| | Inspection | Verification |
|---|---|---|
| Network | Never | One HTTPS request to `--jwks` |
| Signature, `exp`/`nbf`/`iat` | Not checked | Checked |
| `aud`, `iss` | Not checked | Checked against `--aud` and `--iss` |
| Unsigned or expired tokens | Shown | Rejected |
| Standard output | Header and payload | Same rendering |
| Standard error on success | The warning line | Empty |
| `--jwks`, `--aud`, `--iss` | Not allowed (usage error) | Allowed |

`aud` and `iss` are required only when you pass `--aud` and `--iss`. `exp` is
never required; it is checked when present.

## Options

| Option | Meaning |
|---|---|
| `--file FILE` | Read the token from a file |
| `--verify` | Verify the signature and claims (requires `--jwks`) |
| `--no-verify` | Inspect without verifying (the default); cannot be combined with `--verify` |
| `--jwks URL` | HTTPS URL of the JWKS; requires `--verify` |
| `--aud AUD` | Expected audience; requires `--verify` |
| `--iss ISS` | Expected issuer; requires `--verify`. Repeat it to accept several issuers: the token's `iss` must equal one of them exactly |
| `--pretty-time` / `--raw` | Show timestamps (`iat`, `exp`, `nbf`, `auth_time`) with ISO dates (the default), or as raw epoch values |

Empty `--jwks`, `--aud` and `--iss` values are rejected.

## Key requirements

Before anything is fetched, the token must pass two checks:

- Its `alg` must be RS256, RS384, RS512, ES256, ES384, ES512, PS256, PS384 or
  PS512. `none`, HMAC and EdDSA are refused.
- Its header must have a `kid`.

The `jku`, `x5u`, `jwk` and `x5c` header values are never used. The JWKS must
contain exactly one signing key with that `kid`:

- `use`, when present, must be `sig`. `key_ops`, when present, must be a list
  of distinct strings that includes `verify` and nothing other than `sign`
  and `verify`. Keys with other usages are ignored. Malformed, contradictory
  or mixed-purpose values (for example `verify` with `encrypt`) are rejected.
  Keys without these fields are accepted.
- A key's `alg`, when present, must equal the token's `alg`, and its key type
  must fit the algorithm. RSA keys must be at least 2048 bits.
- Other keys in the set, including malformed ones, are ignored.

## JWKS retrieval

JWKS retrieval is deliberately strict:

- **HTTPS only**, with certificate and host-name verification. `--jwks` must
  be an absolute `https://` URL with a host and no user name, password or
  fragment. Anything else is rejected before any input is read.
- **No redirects.** If your identity provider redirects, use the final URL;
  `curl -sI https://idp.example.invalid/.well-known/jwks.json` shows it.
- **One request**, with no retries.
- **Timeouts.** Each blocking network operation (connect, TLS handshake, each
  read) times out after 5 seconds. A 15-second response deadline is checked
  once the response headers have arrived and before every read of the body.
  It is not an end-to-end limit: DNS resolution, slowly sent response
  headers, and the read in progress when the deadline passes are not
  interrupted by it.
- **Size limit.** Responses larger than 1 MiB are rejected.
- **Proxies.** `HTTPS_PROXY` and `NO_PROXY` are honoured. On macOS, the
  system proxy settings are used when no proxy environment variable is set.
  The connection is tunnelled through the proxy, and TLS is still verified
  against the `--jwks` host.

## Security limitations

- Inspection establishes nothing: not authenticity, validity or
  authorisation.
- Verification establishes the signature and the claims you configured,
  nothing more. It does not mean that the token is appropriate for any
  particular application.
- The tool is meant for trusted JWKS endpoints that you choose. It is not a
  service for fetching URLs on behalf of others.
- Token input size is not limited.

## Errors and debugging

A failure prints one `Error: …` line with a fixed message. The tool never
echoes the token, claim values, option values, the `--jwks` URL, JWKS
response content, key material or library error text. Usage errors name the
option, but not unexpected extra arguments, unknown option names or the
`--file` path.

To diagnose a problem, set `JWT_DECODE_DEBUG=1` to show the underlying
traceback:

```bash
JWT_DECODE_DEBUG=1 jwt-decode --file token.jwt
```

Debug output may contain sensitive data (tokens, URLs and query strings,
response fragments), so do not share it unredacted.

## Exit status

| Status | Meaning |
|---|---|
| 0 | Token decoded (and verified, with `--verify`) |
| 1 | Malformed token, unreadable input, rejected `--jwks` URL, JWKS retrieval failure, failed verification, or an unexpected internal error |
| 2 | Usage error: no token input, `--file` cannot be opened, `--verify` without `--jwks`, `--verify` with `--no-verify`, `--jwks`/`--aud`/`--iss` without `--verify`, or an empty option value |

## Troubleshooting

### `Error: Invalid token` for a token that looks fine

The token may be truncated, contain line breaks in the middle, or use
unknown `crit` header parameters. Read it from a file to rule out copy and
paste problems.

### Verification fails with a redirect error

The JWKS endpoint redirects. Find the final URL with `curl -sI` and pass that
to `--jwks`.

### Verification fails because no key matches

Check that the token's `kid` appears exactly once among the signing keys in
the JWKS, and that the key's `alg` and type fit the token's algorithm.
