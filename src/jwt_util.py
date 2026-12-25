import http.client
import ipaddress
import json
import os
import ssl
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any, Final, NoReturn, TextIO

import click
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt import exceptions as jwt_errors

# Keys that we will render in a more human-friendly way
TIME_KEYS = ("iat", "exp", "nbf", "auth_time")

#: Written to stderr after every successful inspection (never after
#: verification or a failure). Plain text, so it is safe in any terminal.
WARNING_UNVERIFIED = "WARNING: Signature not verified. Do not trust these claims."

#: Set to "1" to show tracebacks (which may contain sensitive data).
DEBUG_ENV = "JWT_DECODE_DEBUG"

# Fixed user-facing messages. Error output never includes text taken from
# third-party exceptions, which can contain URLs, credentials, key material,
# response content or parts of the token.
MSG_INPUT_ENCODING = "Token input is not valid UTF-8 text"
MSG_INPUT_UNREADABLE = "Could not read the token input"
MSG_MALFORMED = (
    "Malformed token: expected three base64url-encoded segments "
    "with a JSON header and payload"
)
MSG_JWKS_URL = "Invalid --jwks URL"
URL_CHARS = "it contains characters that are not allowed"
URL_MALFORMED = "it is malformed"
URL_SCHEME = "only https:// URLs are supported"
URL_USERINFO = "it must not contain a user name or password"
URL_HOST = "it must include a host"
URL_IPV6 = "IPv6 addresses must be valid, in brackets and without a zone ID"
URL_PORT = "the port is invalid"
URL_FRAGMENT = "it must not contain a fragment (#)"
MSG_JWKS_UNREACHABLE = (
    "Could not retrieve the JWKS from the --jwks URL "
    "(connection failed, timed out or returned an HTTP error)"
)
MSG_JWKS_TIMEOUT = "Could not retrieve the JWKS: the request timed out"
MSG_JWKS_TLS = (
    "Could not retrieve the JWKS: the server's TLS certificate could not be verified"
)
MSG_JWKS_REDIRECT = (
    "Could not retrieve the JWKS: the --jwks URL responded with a redirect, "
    "which is not followed; use the final HTTPS URL"
)
MSG_JWKS_TOO_LARGE = "Could not retrieve the JWKS: the response exceeds the 1 MiB limit"
MSG_JWKS_NOT_JSON = "The JWKS response is not valid JSON"
MSG_JWKS_KEY_SET = "The JWKS response does not contain a usable key set"
MSG_JWKS_NO_KEY = (
    "The JWKS does not provide a signing key matching the token's key ID (kid)"
)
MSG_ALGORITHM = "The token's algorithm is not allowed for JWKS verification"
MSG_NO_KID = "The token has no key ID (kid), which JWKS verification requires"
MSG_AMBIGUOUS_KID = (
    "The JWKS contains more than one signing key with the token's key ID (kid)"
)
MSG_ALG_MISMATCH = (
    "The JWKS key for the token's key ID (kid) is not valid for the token's algorithm"
)
MSG_KEY_USAGE = (
    "The JWKS key for the token's key ID (kid) has invalid key usage metadata "
    "(use or key_ops)"
)
MSG_SHORT_KEY = "The JWKS signing key is shorter than the 2048-bit minimum"
MSG_CONFLICTING_FLAGS = (
    "--verify and --no-verify cannot be used together. Use --verify --jwks URL "
    "to verify, or --no-verify (the default) to inspect."
)
MSG_EXTRA_ARGUMENTS = (
    "Got unexpected extra arguments (not shown). Pass at most one TOKEN "
    "argument, or use --file or standard input."
)
MSG_NO_SUCH_OPTION = "No such option (not shown)."
MSG_CANNOT_OPEN = "cannot open the file: {}"
MSG_UNEXPECTED = (
    "Unexpected internal error ({}). Set " + DEBUG_ENV + "=1 to show a "
    "traceback, which may include sensitive data."
)

# Registered claim names that may be named in an error message.
_REPORTABLE_CLAIMS = frozenset({"aud", "iss", "exp", "nbf", "iat", "sub", "jti"})


class JwtDecodeError(click.ClickException):
    """An expected failure, shown as ``Error: <fixed message>`` with exit 1."""

    exit_code = 1


def _describe_jwt_error(exc: jwt.PyJWTError, *, audience: str | None) -> str:
    """Map a PyJWT exception to a fixed message by type, most specific first."""
    if isinstance(
        exc,
        jwt_errors.PyJWKSetError | jwt_errors.PyJWKError | jwt_errors.InvalidKeyError,
    ):
        return MSG_JWKS_KEY_SET
    if isinstance(exc, jwt_errors.ExpiredSignatureError):
        return "Signature has expired"
    if isinstance(exc, jwt_errors.ImmatureSignatureError):
        return "The token is not yet valid (nbf or iat is in the future)"
    if isinstance(exc, jwt_errors.InvalidAudienceError):
        if audience is None:
            return (
                "Invalid audience: the token has an audience (aud) claim; "
                "pass the expected value with --aud"
            )
        return "Invalid audience: the token's audience does not match --aud"
    if isinstance(exc, jwt_errors.InvalidIssuerError):
        return "Invalid issuer: the token's issuer does not match --iss"
    if isinstance(exc, jwt_errors.MissingRequiredClaimError):
        if exc.claim in _REPORTABLE_CLAIMS:
            return f"The token is missing the required '{exc.claim}' claim"
        return "The token is missing a required claim"
    if isinstance(exc, jwt_errors.InvalidSignatureError):
        return "Signature verification failed"
    if isinstance(exc, jwt_errors.InvalidAlgorithmError):
        return MSG_ALGORITHM
    if isinstance(exc, jwt_errors.InvalidIssuedAtError):
        return "The token's issued-at (iat) claim is invalid"
    if isinstance(exc, jwt_errors.DecodeError):
        return MSG_MALFORMED
    if isinstance(exc, jwt_errors.InvalidTokenError):
        return "Invalid token"
    return "The token could not be decoded or verified"


def format_timestamp_fields(payload: dict[str, Any]) -> dict[str, Any]:
    """Convert common epoch fields to include ISO time alongside raw epoch."""
    formatted: dict[str, Any] = {}
    for key, value in payload.items():
        if key in TIME_KEYS:
            try:
                ts = int(value)
                dt = datetime.fromtimestamp(ts, tz=UTC)
                iso = dt.isoformat()
                formatted[key] = {
                    "raw": value,
                    "iso": iso,
                }
            except TypeError, ValueError, OverflowError, OSError:
                # Not an integer epoch, or outside the platform's time range.
                formatted[key] = value
        else:
            formatted[key] = value
    return formatted


def decode_no_verify(token: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Decode header and payload without verifying the signature (for inspection)."""
    header = jwt.get_unverified_header(token)
    algorithms = [header["alg"]] if "alg" in header else None
    payload = jwt.decode(
        token,
        algorithms=algorithms,
        # Inspection only. _decode warns on stderr and --verify uses verify_with_jwks.
        # nosemgrep: python.jwt.security.unverified-jwt-decode.unverified-jwt-decode
        options={"verify_signature": False, "verify_aud": False},
    )
    return header, payload


#: The application-owned algorithm policy. It is checked against the token
#: header before any network access and passed to PyJWT when verifying.
#: "none", symmetric (HS*) and EdDSA algorithms are deliberately excluded.
VERIFY_ALGORITHMS: Final[frozenset[str]] = frozenset(
    {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512", "PS256", "PS384", "PS512"}
)

#: The JWK key type each algorithm family requires (RFC 7518 section 3).
_KEY_TYPES: Final[dict[str, str]] = {"RS": "RSA", "PS": "RSA", "ES": "EC"}

_MIN_RSA_BITS = 2048

#: The only ``key_ops`` values allowed alongside ``verify`` (RFC 7517 4.3).
_SIGNATURE_OPS: Final = frozenset({"sign", "verify"})

#: JWKS retrieval limits (D10). The timeout applies to each blocking socket
#: operation. The deadline is checked once the response headers have arrived
#: and before every body read; it does not interrupt DNS resolution, header
#: reception or a read already in progress (see the README).
JWKS_TIMEOUT_SECONDS: Final = 5
JWKS_DEADLINE_SECONDS: Final = 15
JWKS_MAX_BYTES: Final = 1024 * 1024
_READ_SIZE = 64 * 1024


def verify_with_jwks(
    token: str,
    jwks_url: str,
    audience: str | None = None,
    issuer: list[str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Verify token using a JWKS URL; returns (header, payload)."""
    header, alg, kid = _check_header_for_jwks(token)
    key = _select_jwk(_fetch_jwks(jwks_url), kid, alg)
    try:
        payload = jwt.decode(
            token,
            key=key,
            algorithms=sorted(VERIFY_ALGORITHMS),
            audience=audience,
            issuer=issuer,
            options={"enforce_minimum_key_length": True},
        )
    except jwt_errors.InvalidKeyError as exc:
        public_key = key.key
        if (
            isinstance(public_key, rsa.RSAPublicKey)
            and public_key.key_size < _MIN_RSA_BITS
        ):
            raise JwtDecodeError(MSG_SHORT_KEY) from exc
        raise
    return header, payload


def _check_header_for_jwks(token: str) -> tuple[dict[str, Any], str, str]:
    """Check the untrusted header before anything is fetched.

    Only ``alg`` and ``kid`` are read, and only to select among approved
    options. ``jku``, ``x5u``, ``jwk`` and ``x5c`` are never used.
    """
    header = jwt.get_unverified_header(token)
    alg = header.get("alg")
    if not isinstance(alg, str) or alg not in VERIFY_ALGORITHMS:
        raise JwtDecodeError(MSG_ALGORITHM)
    kid = header.get("kid")
    if not isinstance(kid, str) or not kid:
        raise JwtDecodeError(MSG_NO_KID)
    return header, alg, kid


def _fetch_jwks(jwks_url: str) -> Any:
    """Make the single, bounded HTTPS request for the JWKS and parse it.

    The opener is built from an explicit handler list, so only https can be
    opened (UnknownHandler refuses anything else), no redirect handler exists
    (a 3xx becomes an HTTPError), and certificates and host names are always
    verified. ProxyHandler keeps HTTPS_PROXY/NO_PROXY working: an https
    request is always tunnelled with CONNECT and verified against the --jwks
    host. The opener is never installed globally.
    """
    deadline = time.monotonic() + JWKS_DEADLINE_SECONDS
    opener = urllib.request.OpenerDirector()
    for handler in (
        urllib.request.ProxyHandler(),
        urllib.request.UnknownHandler(),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
        urllib.request.HTTPDefaultErrorHandler(),
        urllib.request.HTTPErrorProcessor(),
    ):
        opener.add_handler(handler)
    request = urllib.request.Request(jwks_url, headers={"Accept": "application/json"})
    try:
        with opener.open(request, timeout=JWKS_TIMEOUT_SECONDS) as response:
            if response.status != 200:
                raise JwtDecodeError(MSG_JWKS_UNREACHABLE)
            body = _read_limited(response, deadline)
    except urllib.error.HTTPError as exc:
        exc.close()  # it holds the connection
        if 300 <= exc.code < 400:
            raise JwtDecodeError(MSG_JWKS_REDIRECT) from exc
        raise JwtDecodeError(MSG_JWKS_UNREACHABLE) from exc
    except urllib.error.URLError as exc:
        raise JwtDecodeError(_connection_failure(exc.reason)) from exc
    except (OSError, http.client.HTTPException) as exc:
        raise JwtDecodeError(_connection_failure(exc)) from exc
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        # ValueError includes JSONDecodeError and the integer-digit limit;
        # RecursionError comes from deeply nested arrays or objects.
        raise JwtDecodeError(MSG_JWKS_NOT_JSON) from exc


def _read_limited(response: http.client.HTTPResponse, deadline: float) -> bytes:
    """Read at most JWKS_MAX_BYTES, starting no read after the deadline."""
    chunks: list[bytes] = []
    total = 0
    while True:
        if time.monotonic() > deadline:
            raise JwtDecodeError(MSG_JWKS_TIMEOUT)
        if not chunks and (response.length or 0) > JWKS_MAX_BYTES:
            raise JwtDecodeError(MSG_JWKS_TOO_LARGE)  # declared size
        chunk = response.read1(_READ_SIZE)
        if not chunk:
            if response.length:  # the connection closed before Content-Length
                raise http.client.IncompleteRead(b"", response.length)
            return b"".join(chunks)
        total += len(chunk)
        if total > JWKS_MAX_BYTES:
            raise JwtDecodeError(MSG_JWKS_TOO_LARGE)
        chunks.append(chunk)


def _connection_failure(reason: object) -> str:
    """Classify a transport failure by exception type, never by its text."""
    if isinstance(reason, TimeoutError):
        return MSG_JWKS_TIMEOUT
    if isinstance(reason, ssl.SSLCertVerificationError):
        return MSG_JWKS_TLS
    return MSG_JWKS_UNREACHABLE


def _is_signing_key(member: dict[str, Any]) -> bool:
    """Classify a JWK's optional ``use`` and ``key_ops`` (RFC 7517 4.2-4.3).

    Returns whether the key may verify signatures. Malformed or contradictory
    metadata raises, because the key's intended role is then unknown. A key
    whose ``key_ops`` include ``verify`` must be single-purpose: only
    ``sign`` and ``verify`` may appear, with or without ``use`` (RFC 7517
    4.3 says unrelated operations should not be combined).
    """
    by_use: bool | None = None
    if "use" in member:
        use = member["use"]
        if not isinstance(use, str):
            raise JwtDecodeError(MSG_KEY_USAGE)
        by_use = use == "sig"
    by_ops: bool | None = None
    if "key_ops" in member:
        ops = member["key_ops"]
        if (
            not isinstance(ops, list)
            or not all(isinstance(op, str) for op in ops)
            or len(set(ops)) != len(ops)
        ):
            raise JwtDecodeError(MSG_KEY_USAGE)
        by_ops = "verify" in ops
        if by_ops and not _SIGNATURE_OPS.issuperset(ops):
            raise JwtDecodeError(MSG_KEY_USAGE)
    if by_use is not None and by_ops is not None and by_use != by_ops:
        raise JwtDecodeError(MSG_KEY_USAGE)
    return next((v for v in (by_use, by_ops) if v is not None), True)


def _select_jwk(document: Any, kid: str, alg: str) -> jwt.PyJWK:
    """Return the single signing key for ``kid``, bound to ``alg``.

    Only members whose ``kid`` matches are examined, so malformed or
    duplicated unrelated keys never affect the result.
    """
    keys = document.get("keys") if isinstance(document, dict) else None
    if not isinstance(keys, list) or not any(isinstance(k, dict) for k in keys):
        raise JwtDecodeError(MSG_JWKS_KEY_SET)
    matching = [k for k in keys if isinstance(k, dict) and k.get("kid") == kid]
    candidates = [k for k in matching if _is_signing_key(k)]
    if not candidates:
        raise JwtDecodeError(MSG_JWKS_NO_KEY)
    if len(candidates) > 1:
        raise JwtDecodeError(MSG_AMBIGUOUS_KID)
    (candidate,) = candidates
    if "alg" in candidate and candidate["alg"] != alg:
        raise JwtDecodeError(MSG_ALG_MISMATCH)
    kty = candidate.get("kty")
    if isinstance(kty, str) and kty != _KEY_TYPES[alg[:2]]:
        raise JwtDecodeError(MSG_ALG_MISMATCH)
    try:
        # Bind the key to the token's allowlisted algorithm rather than the
        # JWK's inferred one, so alg-less RSA keys keep working with PS*/RS*.
        return jwt.PyJWK(candidate, algorithm=alg)
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        raise JwtDecodeError(MSG_JWKS_KEY_SET) from exc


def pretty_print_jwt(header: dict[str, Any], payload: dict[str, Any]) -> None:
    print("=== Header ===")
    print(json.dumps(header, indent=2, sort_keys=True, ensure_ascii=False))
    print()
    print("=== Payload ===")
    print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))


def _read_token_from_inputs(token: str | None, token_file: TextIO | None) -> str:
    if token:
        return token.strip()
    try:
        if token_file:
            return token_file.read().strip()
        if not sys.stdin.isatty():
            data = sys.stdin.read().strip()
            if data:
                return data
    except UnicodeDecodeError as exc:
        raise JwtDecodeError(MSG_INPUT_ENCODING) from exc
    except OSError as exc:
        raise JwtDecodeError(MSG_INPUT_UNREADABLE) from exc
    raise click.UsageError("TOKEN argument, --file, or stdin input is required")


# Printable ASCII without space and backslash. Checked on the raw string
# because urlsplit silently drops tab, CR, LF and leading control characters,
# and because WHATWG and RFC 3986 parsers disagree about backslashes.
_URL_CHARACTERS = frozenset(map(chr, range(0x21, 0x7F))) - {"\\"}


def _validate_jwks_url(url: str) -> None:
    """Accept only an absolute https URL with a host; see design §6.

    Every rejection is a fixed reason: the URL may carry credentials or
    tokens, so no part of it is ever included in the message.
    """

    def reject(reason: str) -> NoReturn:
        raise JwtDecodeError(f"{MSG_JWKS_URL}: {reason}")

    if not set(url) <= _URL_CHARACTERS:
        reject(URL_CHARS)
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError as exc:  # e.g. an invalid bracketed IPv6 address
        raise JwtDecodeError(f"{MSG_JWKS_URL}: {URL_MALFORMED}") from exc
    if parts.scheme.lower() != "https":
        reject(URL_SCHEME)
    netloc = parts.netloc
    if "@" in netloc:
        reject(URL_USERINFO)
    if not parts.hostname:
        reject(URL_HOST)
    if netloc.startswith("["):
        # urlsplit has already rejected unbalanced brackets and any text
        # between "]" and the port.
        literal = netloc[1:].partition("]")[0]
        if "%" in literal:
            reject(URL_IPV6)
        try:
            ipaddress.IPv6Address(literal)
        except ValueError as exc:
            raise JwtDecodeError(f"{MSG_JWKS_URL}: {URL_IPV6}") from exc
    elif netloc.count(":") > 1:
        reject(URL_IPV6)
    try:
        port = parts.port
    except ValueError as exc:  # non-numeric or out of range
        raise JwtDecodeError(f"{MSG_JWKS_URL}: {URL_PORT}") from exc
    if port == 0 or netloc.endswith(":"):
        reject(URL_PORT)
    if "#" in url:
        reject(URL_FRAGMENT)


def _non_blank(ctx: click.Context, param: click.Parameter, value: Any) -> Any:
    """Click callback: reject empty or whitespace-only values.

    The message names the option (Click adds it) but never echoes the value.
    Values are otherwise passed through unchanged.
    """
    values = value if isinstance(value, tuple) else (value,)
    if any(item is not None and not item.strip() for item in values):
        raise click.BadParameter("must not be empty")
    return value


def _check_options(
    verify: bool,
    no_verify: bool,
    jwks: str | None,
    aud: str | None,
    iss: tuple[str, ...],
) -> None:
    """Reject contradictory or ineffective options before reading any input."""
    if verify and no_verify:
        raise click.UsageError(MSG_CONFLICTING_FLAGS)
    if not verify:
        given = [
            name
            for name, present in (
                ("--jwks", jwks is not None),
                ("--aud", aud is not None),
                ("--iss", bool(iss)),
            )
            if present
        ]
        if given:
            one = len(given) == 1
            raise click.UsageError(
                f"{', '.join(given)} {'requires' if one else 'require'} --verify. "
                f"Add --verify --jwks URL, or remove {'it' if one else 'them'}."
            )
    elif jwks is None:
        raise click.UsageError("--jwks is required when using --verify")
    else:
        _validate_jwks_url(jwks)


class _TokenFile(click.File):
    """``click.File`` whose open errors give the reason but never the path."""

    def convert(self, value: Any, param: click.Parameter | None, ctx: Any) -> Any:
        try:
            return super().convert(value, param, ctx)
        except click.BadParameter as exc:
            # Click formats the path into its message; it chains the OSError.
            cause = exc.__context__
            reason = getattr(cause, "strerror", None) or "unknown error"
            raise click.BadParameter(
                MSG_CANNOT_OPEN.format(reason), ctx, param
            ) from None


def _no_such_option_message(possibilities: Iterable[str] | None) -> str:
    """The fixed unknown-option message plus Click's suggested option names.

    The suggestions are formatted here rather than passed back to Click,
    whose handling of them changed in 8.5 (it re-filters them against the
    option name, which is deliberately not shown).
    """
    names = sorted(possibilities or ())
    if not names:
        return MSG_NO_SUCH_OPTION
    if len(names) == 1:
        return f"{MSG_NO_SUCH_OPTION} Did you mean {names[0]}?"
    return f"{MSG_NO_SUCH_OPTION} (Possible options: {', '.join(names)})"


class _Command(click.Command):
    """A command whose parse-time usage errors never echo argument values.

    Click reports these before the command body runs, so they cannot be
    handled there. Extra arguments are allowed by the context settings and
    rejected here with a fixed message; an unknown option keeps only Click's
    suggestions, which are always existing option names. Other parse-time
    errors already contain option names only.
    """

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        try:
            rest = super().parse_args(ctx, args)
        except click.NoSuchOption as exc:
            raise click.NoSuchOption(
                "", _no_such_option_message(exc.possibilities), ctx=ctx
            ) from None
        if ctx.args and not ctx.resilient_parsing:
            raise click.UsageError(MSG_EXTRA_ARGUMENTS, ctx)
        return rest


@click.command(
    cls=_Command,
    context_settings={"help_option_names": ["-h", "--help"], "allow_extra_args": True},
)
@click.argument("token", required=False)
@click.option(
    "--file",
    "token_file",
    type=_TokenFile("r"),
    help="Read token from file instead of argument or stdin",
)
@click.option(
    "--verify",
    is_flag=True,
    default=False,
    help="Verify the signature and claims using --jwks (off by default).",
)
@click.option(
    "--no-verify",
    is_flag=True,
    default=False,
    help="Inspect without verifying (the default). Cannot be combined with --verify.",
)
@click.option(
    "--jwks",
    callback=_non_blank,
    help="HTTPS URL of the JWKS to verify against; requires --verify.",
)
@click.option(
    "--aud",
    callback=_non_blank,
    help="Expected audience (aud); requires --verify.",
)
@click.option(
    "--iss",
    multiple=True,
    callback=_non_blank,
    help="Expected issuer (iss); requires --verify. Repeat to accept several.",
)
@click.option(
    "--raw/--pretty-time",
    default=False,
    help="Print raw timestamps (raw) or include ISO times (pretty-time)",
)
def cli(
    token: str | None,
    token_file: TextIO | None,
    verify: bool,
    no_verify: bool,
    jwks: str | None,
    aud: str | None,
    iss: tuple[str, ...],
    raw: bool,
) -> None:
    """Decode a JSON Web Token.

    TOKEN may be provided as an argument, via --file, or via stdin.
    By default, signature verification is disabled (inspection mode).
    Enable --verify with --jwks to verify using a JWKS endpoint.
    """
    debug = os.environ.get(DEBUG_ENV) == "1"
    try:
        _check_options(verify, no_verify, jwks, aud, iss)
        _decode(token, token_file, verify, jwks, aud, iss, raw)
    except JwtDecodeError as exc:
        if debug:
            traceback.print_exception(exc, file=sys.stderr)
        raise
    except click.ClickException, click.exceptions.Exit, click.Abort:
        raise
    except Exception as exc:
        # Public boundary: an unexpected error is a defect. Report only its
        # type, because its message or chained exceptions may hold secrets.
        if debug:
            raise
        raise JwtDecodeError(MSG_UNEXPECTED.format(type(exc).__name__)) from None


def _decode(
    token: str | None,
    token_file: TextIO | None,
    verify: bool,
    jwks: str | None,
    aud: str | None,
    iss: tuple[str, ...],
    raw: bool,
) -> None:
    tok = _read_token_from_inputs(token, token_file)
    try:
        if verify:
            assert jwks is not None  # guaranteed by _check_options
            header, payload = verify_with_jwks(tok, jwks, aud, list(iss) or None)
        else:
            header, payload = decode_no_verify(tok)
    except jwt.PyJWTError as exc:
        audience = aud if verify else None
        raise JwtDecodeError(_describe_jwt_error(exc, audience=audience)) from exc

    if not raw:
        payload = format_timestamp_fields(payload)

    pretty_print_jwt(header, payload)
    if not verify:
        click.echo(WARNING_UNVERIFIED, err=True)


if __name__ == "__main__":
    cli()
