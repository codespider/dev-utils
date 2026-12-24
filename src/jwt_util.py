import http.client
import ipaddress
import json
import os
import sys
import traceback
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from typing import Any, NoReturn, TextIO

import click
import jwt
from jwt import PyJWKClient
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
MSG_JWKS_NOT_JSON = "The JWKS response is not valid JSON"
MSG_JWKS_KEY_SET = "The JWKS response does not contain a usable key set"
MSG_JWKS_NO_KEY = (
    "The JWKS does not provide a signing key matching the token's key ID (kid)"
)
MSG_CONFLICTING_FLAGS = (
    "--verify and --no-verify cannot be used together. Use --verify --jwks URL "
    "to verify, or --no-verify (the default) to inspect."
)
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
    if isinstance(exc, jwt_errors.PyJWKClientConnectionError):
        return MSG_JWKS_UNREACHABLE
    if isinstance(exc, jwt_errors.PyJWKClientError):
        return MSG_JWKS_NO_KEY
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
        return "The token's algorithm is not allowed for JWKS verification"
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
            except (TypeError, ValueError, OverflowError, OSError):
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
        options={"verify_signature": False, "verify_aud": False},
    )
    return header, payload


def verify_with_jwks(
    token: str,
    jwks_url: str,
    audience: str | None = None,
    issuer: list[str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Verify token using a JWKS URL; returns (header, payload)."""
    header = jwt.get_unverified_header(token)
    key = _signing_key(token, jwks_url)
    payload = jwt.decode(
        token,
        key=key,
        algorithms=[
            "RS256",
            "RS384",
            "RS512",
            "ES256",
            "ES384",
            "ES512",
            "PS256",
            "PS384",
            "PS512",
        ],
        audience=audience,
        issuer=issuer,
    )
    return header, payload


def _signing_key(token: str, jwks_url: str) -> Any:
    """Fetch the JWKS and select the key for ``token``.

    PyJWT exceptions propagate unchanged. Other failures that retrieving or
    parsing an untrusted JWKS can raise are mapped to fixed messages here,
    because their meaning depends on this phase.
    """
    try:
        # The same parse PyJWKClient performs, done first so that malformed
        # URLs are reported without contacting anything.
        urllib.request.Request(jwks_url)
    except ValueError as exc:
        raise JwtDecodeError(MSG_JWKS_URL) from exc
    try:
        client = PyJWKClient(jwks_url)
    except jwt_errors.PyJWKClientError as exc:
        # PyJWT >= 2.13 rejects schemes other than http/https here; urllib
        # used to reject them when opening, as a retrieval error.
        raise JwtDecodeError(MSG_JWKS_UNREACHABLE) from exc
    try:
        return client.get_signing_key_from_jwt(token).key
    except jwt_errors.PyJWKClientConnectionError as exc:
        # PyJWT >= 2.14 wraps http.client errors, including InvalidURL.
        if isinstance(exc.__cause__, http.client.InvalidURL):
            raise JwtDecodeError(MSG_JWKS_URL) from exc
        raise
    except http.client.InvalidURL as exc:  # e.g. a non-numeric port
        raise JwtDecodeError(MSG_JWKS_URL) from exc
    except http.client.HTTPException as exc:  # e.g. truncated response
        raise JwtDecodeError(MSG_JWKS_UNREACHABLE) from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise JwtDecodeError(MSG_JWKS_NOT_JSON) from exc
    except (ValueError, TypeError, AttributeError) as exc:
        # Raised by PyJWT/cryptography while loading malformed key material,
        # e.g. RSA numbers out of range, non-string members, non-object keys.
        raise JwtDecodeError(MSG_JWKS_KEY_SET) from exc
    except OSError as exc:  # socket and HTTP errors not wrapped by PyJWT
        raise JwtDecodeError(MSG_JWKS_UNREACHABLE) from exc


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


@click.command(context_settings={"help_option_names": ["-h", "--help"]})
@click.argument("token", required=False)
@click.option(
    "--file",
    "token_file",
    type=click.File("r"),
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
    except (click.ClickException, click.exceptions.Exit, click.Abort):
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
