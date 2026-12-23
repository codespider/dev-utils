"""Behavioural tests for the ``jwt-decode`` command.

Tokens are synthetic. The RSA key pair is generated in memory for each test
module and never written to disk. JWKS retrieval is always simulated, and every
URL uses the reserved ``.invalid`` top-level domain, so no test can reach a
real identity provider.
"""

from __future__ import annotations

import io
import json
import time
import urllib.error
import urllib.request
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jwt
import pytest
from click.testing import CliRunner
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

import jwt_util

JWKS_URL = "https://jwks.example.invalid/keys"
ISSUER = "https://issuer.example.invalid"
TIME_CLAIMS = ("iat", "exp", "nbf", "auth_time")


# ---- helpers ---------------------------------------------------------------


@dataclass
class Result:
    exit_code: int
    stdout: str
    stderr: str
    exception: BaseException | None


def run(
    *args: str, input: str | bytes | None = None, env: Mapping[str, str] | None = None
) -> Result:
    result = CliRunner().invoke(jwt_util.cli, list(args), input=input, env=env)
    return Result(result.exit_code, result.stdout, result.stderr, result.exception)


def unsigned(payload: dict[str, Any], headers: dict[str, Any] | None = None) -> str:
    # PyJWT's "none" algorithm treats an empty key as no key.
    return jwt.encode(payload, "", algorithm="none", headers=headers)


def payload_of(stdout: str) -> dict[str, Any]:
    section = stdout.split("=== Payload ===\n", 1)[1]
    decoded: dict[str, Any] = json.loads(section)
    return decoded


def assert_expected_failure(result: Result, *secrets: str) -> None:
    """One ``Error:`` line on stderr, nothing on stdout, exit 1, no leaks."""
    assert result.exit_code == 1, result
    assert result.stdout == ""
    assert result.stderr.startswith("Error: ")
    assert result.stderr.count("\n") == 1, result.stderr
    assert "Traceback" not in result.stderr
    for secret in secrets:
        assert secret not in result.stderr


@dataclass(frozen=True)
class KeyPair:
    private: rsa.RSAPrivateKey
    jwk: dict[str, Any]

    def sign(self, payload: dict[str, Any], kid: str | None = "k1") -> str:
        headers = {"kid": kid} if kid is not None else None
        return jwt.encode(payload, self.private, algorithm="RS256", headers=headers)


@pytest.fixture(scope="module")
def keys() -> KeyPair:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = RSAAlgorithm.to_jwk(private.public_key(), as_dict=True)
    jwk.update(kid="k1", use="sig", alg="RS256")
    return KeyPair(private, jwk)


@pytest.fixture
def jwks(monkeypatch: pytest.MonkeyPatch, keys: KeyPair) -> dict[str, Any]:
    """Serve a JWKS containing the test key; the dict may be edited by a test."""
    document: dict[str, Any] = {"keys": [keys.jwk]}
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: document)
    return document


@pytest.fixture
def urlopen_calls(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Fail the test if anything tries to open a URL."""
    calls: list[str] = []

    def forbidden(request: object, *args: object, **kwargs: object) -> None:
        calls.append(str(getattr(request, "full_url", request)))
        raise AssertionError("unexpected network access")

    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    yield calls


def valid_claims(**overrides: Any) -> dict[str, Any]:
    claims: dict[str, Any] = {
        "sub": "user-1",
        "aud": "a",
        "iss": ISSUER,
        "exp": int(time.time()) + 600,
    }
    claims.update(overrides)
    return claims


# ---- command interface -----------------------------------------------------


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_help_lists_every_option(flag: str) -> None:
    result = run(flag)
    assert result.exit_code == 0
    for option in (
        "--file",
        "--verify / --no-verify",
        "--jwks",
        "--aud",
        "--iss",
        "--raw / --pretty-time",
    ):
        assert option in result.stdout


# ---- input handling ----------------------------------------------------------


def test_positional_token() -> None:
    result = run(unsigned({"sub": "positional"}))
    assert result.exit_code == 0, result
    assert payload_of(result.stdout)["sub"] == "positional"


def test_token_from_file(tmp_path: Path) -> None:
    token_file = tmp_path / "token.jwt"
    token_file.write_text(unsigned({"sub": "file"}) + "\n")
    result = run("--file", str(token_file))
    assert result.exit_code == 0, result
    assert payload_of(result.stdout)["sub"] == "file"


def test_token_from_piped_stdin_is_stripped() -> None:
    result = run(input=f"\n  {unsigned({'sub': 'stdin'})} \n\n")
    assert result.exit_code == 0, result
    assert payload_of(result.stdout)["sub"] == "stdin"


def test_positional_whitespace_is_stripped() -> None:
    result = run(f"  {unsigned({'sub': 'padded'})}\n")
    assert result.exit_code == 0, result
    assert payload_of(result.stdout)["sub"] == "padded"


def test_positional_wins_over_file_and_stdin(tmp_path: Path) -> None:
    token_file = tmp_path / "token.jwt"
    token_file.write_text(unsigned({"sub": "file"}))
    result = run(
        unsigned({"sub": "positional"}),
        "--file",
        str(token_file),
        input=unsigned({"sub": "stdin"}),
    )
    assert payload_of(result.stdout)["sub"] == "positional"


def test_file_wins_over_stdin(tmp_path: Path) -> None:
    token_file = tmp_path / "token.jwt"
    token_file.write_text(unsigned({"sub": "file"}))
    result = run("--file", str(token_file), input=unsigned({"sub": "stdin"}))
    assert payload_of(result.stdout)["sub"] == "file"


@pytest.mark.parametrize("stdin", ["", "  \n\n"])
def test_missing_input_is_a_usage_error(stdin: str) -> None:
    result = run(input=stdin)
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "TOKEN argument, --file, or stdin input is required" in result.stderr


def test_missing_file_is_a_usage_error(tmp_path: Path) -> None:
    result = run("--file", str(tmp_path / "absent.jwt"))
    assert result.exit_code == 2
    assert "Invalid value for '--file'" in result.stderr
    assert "No such file or directory" in result.stderr


def test_whitespace_only_positional_is_not_missing_input() -> None:
    result = run("   ")
    assert_expected_failure(result)


@pytest.mark.parametrize("token", ["abc", "not.a.jwt", "a.b.c.d"])
def test_malformed_token(token: str) -> None:
    assert_expected_failure(run(token), token)


def test_malformed_token_segments_are_not_echoed() -> None:
    good = unsigned({"sub": "x"})
    header, payload, _ = good.split(".")
    broken = f"{header}.{payload[:-4]}!!!!."
    assert_expected_failure(run(broken), broken, header)


def test_non_utf8_file_is_an_expected_failure(tmp_path: Path) -> None:
    token_file = tmp_path / "token.jwt"
    token_file.write_bytes(b"\xff\xfe\xfa not utf-8")
    assert_expected_failure(run("--file", str(token_file)))


# ---- output ------------------------------------------------------------------


def test_header_and_payload_rendering_is_exact() -> None:
    token = unsigned(
        {
            "sub": "x",
            "admin": True,
            "n": 1.5,
            "nested": {"b": [1, None], "a": "Zoë ✓"},
            "custom": {"roles": ["r1", "r2"], "count": 3, "empty": None},
        },
        headers={"typ": "JWT"},
    )
    result = run("--raw", token)
    assert result.exit_code == 0, result
    assert result.stdout == (
        "=== Header ===\n"
        "{\n"
        '  "alg": "none",\n'
        '  "typ": "JWT"\n'
        "}\n"
        "\n"
        "=== Payload ===\n"
        "{\n"
        '  "admin": true,\n'
        '  "custom": {\n'
        '    "count": 3,\n'
        '    "empty": null,\n'
        '    "roles": [\n'
        '      "r1",\n'
        '      "r2"\n'
        "    ]\n"
        "  },\n"
        '  "n": 1.5,\n'
        '  "nested": {\n'
        '    "a": "Zoë ✓",\n'
        '    "b": [\n'
        "      1,\n"
        "      null\n"
        "    ]\n"
        "  },\n"
        '  "sub": "x"\n'
        "}\n"
    )
    assert result.stderr == ""


def test_custom_header_fields_are_rendered() -> None:
    result = run(unsigned({"sub": "x"}, headers={"kid": "key-7", "cty": "JWT"}))
    header = json.loads(result.stdout.split("\n\n=== Payload ===")[0].split("\n", 1)[1])
    assert header == {"alg": "none", "typ": "JWT", "kid": "key-7", "cty": "JWT"}


# ---- timestamps --------------------------------------------------------------


@pytest.mark.parametrize("claim", TIME_CLAIMS)
@pytest.mark.parametrize(
    ("value", "iso"),
    [
        (0, "1970-01-01T00:00:00+00:00"),
        (1700000000, "2023-11-14T22:13:20+00:00"),
        ("1700000000", "2023-11-14T22:13:20+00:00"),
        (-1, "1969-12-31T23:59:59+00:00"),
        # Existing int() conversion, pinned deliberately: bool and float.
        (True, "1970-01-01T00:00:01+00:00"),
        (1.9, "1970-01-01T00:00:01+00:00"),
    ],
)
def test_time_claims_are_rendered(claim: str, value: Any, iso: str) -> None:
    result = run(unsigned({claim: value, "created": 0}))
    assert result.exit_code == 0, result
    payload = payload_of(result.stdout)
    assert payload[claim] == {"iso": iso, "raw": value}
    assert payload["created"] == 0


@pytest.mark.parametrize("claim", TIME_CLAIMS)
@pytest.mark.parametrize("value", [None, "abc", "1.5", [1], {"t": 1}, 10**20])
def test_unconvertible_time_claims_are_unchanged(claim: str, value: Any) -> None:
    result = run(unsigned({claim: value}))
    assert result.exit_code == 0, result
    assert payload_of(result.stdout)[claim] == value


def test_raw_mode_leaves_timestamps_unchanged() -> None:
    result = run("--raw", unsigned({"exp": 5, "iat": 0}))
    assert payload_of(result.stdout) == {"exp": 5, "iat": 0}


def test_pretty_time_is_the_default_and_explicit() -> None:
    token = unsigned({"exp": 5})
    assert run(token).stdout == run("--pretty-time", token).stdout


# ---- inspection --------------------------------------------------------------


def test_inspection_accepts_expired_signed_token(
    keys: KeyPair, urlopen_calls: list[str]
) -> None:
    token = keys.sign(valid_claims(exp=int(time.time()) - 600))
    result = run(token)
    assert result.exit_code == 0, result
    assert payload_of(result.stdout)["sub"] == "user-1"


def test_inspection_ignores_verification_options(urlopen_calls: list[str]) -> None:
    token = unsigned({"aud": "a", "iss": "x"})
    result = run("--jwks", JWKS_URL, "--aud", "b", "--iss", "y", token)
    assert result.exit_code == 0, result
    assert urlopen_calls == []


def test_explicit_no_verify(urlopen_calls: list[str]) -> None:
    assert run("--no-verify", unsigned({"sub": "x"})).exit_code == 0


# ---- verification ------------------------------------------------------------


def test_verify_requires_jwks() -> None:
    result = run("--verify", unsigned({"sub": "x"}))
    assert result.exit_code == 2
    assert "--jwks is required when using --verify" in result.stderr


def test_successful_verification(keys: KeyPair, jwks: dict[str, Any]) -> None:
    token = keys.sign(valid_claims())
    result = run("--verify", "--jwks", JWKS_URL, "--aud", "a", "--iss", ISSUER, token)
    assert result.exit_code == 0, result
    assert payload_of(result.stdout)["sub"] == "user-1"
    assert '"kid": "k1"' in result.stdout


def test_verification_accepts_any_of_several_issuers(
    keys: KeyPair, jwks: dict[str, Any]
) -> None:
    token = keys.sign(valid_claims())
    result = run(
        "--verify",
        "--jwks",
        JWKS_URL,
        "--aud",
        "a",
        "--iss",
        "https://other.example.invalid",
        "--iss",
        ISSUER,
        token,
    )
    assert result.exit_code == 0, result


@pytest.mark.parametrize(
    ("claims", "extra"),
    [
        (valid_claims(exp=int(time.time()) - 600), ["--aud", "a"]),
        (valid_claims(), ["--aud", "b"]),
        (valid_claims(), []),
        (valid_claims(), ["--aud", "a", "--iss", "https://other.example.invalid"]),
        (valid_claims(nbf=int(time.time()) + 3600), ["--aud", "a"]),
    ],
    ids=["expired", "wrong-aud", "aud-not-expected", "wrong-iss", "not-yet-valid"],
)
def test_verification_failures(
    keys: KeyPair, jwks: dict[str, Any], claims: dict[str, Any], extra: list[str]
) -> None:
    token = keys.sign(claims)
    result = run("--verify", "--jwks", JWKS_URL, *extra, token)
    assert_expected_failure(result, token, token.split(".")[2])


def test_unsigned_token_is_rejected_by_verification(jwks: dict[str, Any]) -> None:
    token = unsigned(valid_claims())
    assert_expected_failure(run("--verify", "--jwks", JWKS_URL, token), token)


def test_unknown_kid_is_rejected(keys: KeyPair, jwks: dict[str, Any]) -> None:
    token = keys.sign(valid_claims(), kid="other")
    assert_expected_failure(run("--verify", "--jwks", JWKS_URL, token), token)


def test_tampered_signature_is_rejected(keys: KeyPair, jwks: dict[str, Any]) -> None:
    token = keys.sign(valid_claims())
    other = keys.sign(valid_claims(sub="someone-else"))
    forged = ".".join([*other.split(".")[:2], token.split(".")[2]])
    assert_expected_failure(
        run("--verify", "--jwks", JWKS_URL, "--aud", "a", forged), forged
    )


@pytest.mark.parametrize(
    "document",
    [{"keys": []}, {"nope": 1}, ["not", "an", "object"]],
    ids=["no-keys", "no-keys-member", "not-an-object"],
)
def test_malformed_jwks_document(
    keys: KeyPair, jwks: dict[str, Any], document: Any
) -> None:
    jwks.clear()
    if isinstance(document, dict):
        jwks.update(document)
    else:
        jwks["keys"] = document
    token = keys.sign(valid_claims())
    assert_expected_failure(run("--verify", "--jwks", JWKS_URL, token), token)


@pytest.mark.parametrize(
    "error",
    [
        urllib.error.URLError("connection refused"),
        TimeoutError("timed out"),
    ],
    ids=["url-error", "timeout"],
)
def test_unavailable_jwks_endpoint(
    monkeypatch: pytest.MonkeyPatch, keys: KeyPair, error: Exception
) -> None:
    def failing(*args: object, **kwargs: object) -> None:
        raise error

    monkeypatch.setattr(urllib.request, "urlopen", failing)
    token = keys.sign(valid_claims())
    assert_expected_failure(run("--verify", "--jwks", JWKS_URL, token), token)


def test_non_json_jwks_response(monkeypatch: pytest.MonkeyPatch, keys: KeyPair) -> None:
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *args, **kwargs: io.BytesIO(b"<html>not json</html>"),
    )
    token = keys.sign(valid_claims())
    assert_expected_failure(run("--verify", "--jwks", JWKS_URL, token), token)


# ---- sanitised error messages ----------------------------------------------

SENTINEL = "s3ntinel-7f3a9c"

MALFORMED = (
    "Error: Malformed token: expected three base64url-encoded segments "
    "with a JSON header and payload\n"
)
JWKS_URL_INVALID = "Error: Invalid --jwks URL\n"
JWKS_UNREACHABLE = (
    "Error: Could not retrieve the JWKS from the --jwks URL "
    "(connection failed, timed out or returned an HTTP error)\n"
)
JWKS_NOT_JSON = "Error: The JWKS response is not valid JSON\n"
JWKS_KEY_SET = "Error: The JWKS response does not contain a usable key set\n"
JWKS_NO_KEY = (
    "Error: The JWKS does not provide a signing key matching the token's key ID (kid)\n"
)


def assert_no_leak(result: Result, *secrets: str) -> None:
    assert result.exit_code == 1, result
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    for secret in secrets:
        assert secret not in result.stdout
        assert secret not in result.stderr


@pytest.mark.parametrize("token", ["abc", "not.a.jwt", "   ", "a.b.c.d"])
def test_malformed_token_message(token: str) -> None:
    assert run(token).stderr == MALFORMED


def test_non_utf8_input_message(tmp_path: Path) -> None:
    token_file = tmp_path / "token.jwt"
    token_file.write_bytes(b"\xff\xfe\xfa not utf-8")
    result = run("--file", str(token_file))
    assert result.stderr == "Error: Token input is not valid UTF-8 text\n"
    assert result.exit_code == 1


@pytest.mark.parametrize(
    ("claims", "extra", "message"),
    [
        (
            valid_claims(exp=int(time.time()) - 600),
            ["--aud", "a"],
            "Signature has expired",
        ),
        (
            valid_claims(),
            ["--aud", "b"],
            "Invalid audience: the token's audience does not match --aud",
        ),
        (
            valid_claims(),
            [],
            "Invalid audience: the token has an audience (aud) claim; "
            "pass the expected value with --aud",
        ),
        (
            valid_claims(),
            ["--aud", "a", "--iss", "https://other.example.invalid"],
            "Invalid issuer: the token's issuer does not match --iss",
        ),
        (
            valid_claims(nbf=int(time.time()) + 3600),
            ["--aud", "a"],
            "The token is not yet valid (nbf or iat is in the future)",
        ),
        (
            {k: v for k, v in valid_claims().items() if k != "aud"},
            ["--aud", "a"],
            "The token is missing the required 'aud' claim",
        ),
    ],
    ids=[
        "expired",
        "wrong-aud",
        "aud-not-expected",
        "wrong-iss",
        "not-yet-valid",
        "missing-aud",
    ],
)
def test_verification_failure_messages(
    keys: KeyPair,
    jwks: dict[str, Any],
    claims: dict[str, Any],
    extra: list[str],
    message: str,
) -> None:
    result = run("--verify", "--jwks", JWKS_URL, *extra, keys.sign(claims))
    assert result.stderr == f"Error: {message}\n"
    assert result.exit_code == 1


def test_unknown_key_message(keys: KeyPair, jwks: dict[str, Any]) -> None:
    for token in (keys.sign(valid_claims(), kid="other"), unsigned(valid_claims())):
        assert run("--verify", "--jwks", JWKS_URL, token).stderr == JWKS_NO_KEY


def test_tampered_signature_message(keys: KeyPair, jwks: dict[str, Any]) -> None:
    token = keys.sign(valid_claims())
    other = keys.sign(valid_claims(sub="someone-else"))
    forged = ".".join([*other.split(".")[:2], token.split(".")[2]])
    result = run("--verify", "--jwks", JWKS_URL, "--aud", "a", forged)
    assert result.stderr == "Error: Signature verification failed\n"


def test_disallowed_algorithm_message(jwks: dict[str, Any]) -> None:
    # A symmetric JWK paired with an HS256 token: the policy still only
    # accepts RS/ES/PS algorithms, so verification must refuse it.
    jwks["keys"] = [
        {"kty": "oct", "k": "c2VjcmV0LXNlY3JldC1zZWNyZXQtc2VjcmV0", "kid": "k1"}
    ]
    token = jwt.encode(
        valid_claims(),
        "secret-secret-secret-secret-1234",
        algorithm="HS256",
        headers={"kid": "k1"},
    )
    result = run("--verify", "--jwks", JWKS_URL, "--aud", "a", token)
    assert result.stderr == (
        "Error: The token's algorithm is not allowed for JWKS verification\n"
    )


@pytest.mark.parametrize(
    ("document", "expected"),
    [
        ({"keys": []}, JWKS_KEY_SET),
        ({"nope": 1}, JWKS_KEY_SET),
        ({"keys": {"a": 1}}, JWKS_KEY_SET),
        ({"keys": ["not", "an", "object"]}, JWKS_KEY_SET),
        ({"keys": [{"kty": "RSA", "n": "AA", "e": "AQAB", "kid": "k1"}]}, JWKS_KEY_SET),
        ({"keys": [{"kty": "RSA", "n": 5, "e": "AQAB", "kid": "k1"}]}, JWKS_KEY_SET),
        (["top", "level", "list"], JWKS_NO_KEY),
    ],
    ids=[
        "empty-keys",
        "no-keys-member",
        "keys-not-a-list",
        "keys-not-objects",
        "rsa-invalid-numbers",
        "rsa-non-string-member",
        "not-an-object",
    ],
)
def test_malformed_jwks_messages(
    monkeypatch: pytest.MonkeyPatch, keys: KeyPair, document: Any, expected: str
) -> None:
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: document)
    result = run("--verify", "--jwks", JWKS_URL, keys.sign(valid_claims()))
    assert result.stderr == expected
    assert result.exit_code == 1


def test_non_json_jwks_message(monkeypatch: pytest.MonkeyPatch, keys: KeyPair) -> None:
    body = f"<html>{SENTINEL}</html>".encode()
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda *args, **kwargs: io.BytesIO(body)
    )
    result = run("--verify", "--jwks", JWKS_URL, keys.sign(valid_claims()))
    assert result.stderr == JWKS_NOT_JSON
    assert_no_leak(result, SENTINEL)


@pytest.fixture
def no_sockets(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make any attempted TCP connection fail the test loudly."""
    import socket

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("unexpected network connection")

    monkeypatch.setattr(socket, "create_connection", refuse)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (f"https://user:{SENTINEL}@jwks.example.invalid/keys", JWKS_URL_INVALID),
        (f"https://jwks.example.invalid:{SENTINEL}/keys", JWKS_URL_INVALID),
        (f"notaurl-{SENTINEL}", JWKS_URL_INVALID),
        # urllib parses "user" as an (unsupported) URL scheme and fails when
        # opening it; scheme policy is unchanged, so this is a retrieval error.
        (f"user:{SENTINEL}@jwks.example.invalid/keys", JWKS_UNREACHABLE),
    ],
    ids=["password", "non-numeric-port", "no-scheme", "no-scheme-userinfo"],
)
def test_invalid_jwks_url_is_not_echoed(
    no_sockets: None, keys: KeyPair, url: str, expected: str
) -> None:
    result = run("--verify", "--jwks", url, keys.sign(valid_claims()))
    assert result.stderr == expected
    assert_no_leak(result, SENTINEL, url)


def test_unreachable_jwks_url_query_is_not_echoed(
    monkeypatch: pytest.MonkeyPatch, keys: KeyPair
) -> None:
    url = f"https://jwks.example.invalid/keys?access_token={SENTINEL}"

    def failing(request: urllib.request.Request, *args: object, **kw: object) -> None:
        raise urllib.error.URLError(f"cannot reach {request.full_url}")

    monkeypatch.setattr(urllib.request, "urlopen", failing)
    result = run("--verify", "--jwks", url, keys.sign(valid_claims()))
    assert result.stderr == JWKS_UNREACHABLE
    assert_no_leak(result, SENTINEL)


def _retrieval_errors() -> list[tuple[BaseException, str]]:
    import http.client

    from jwt import exceptions as e

    headers = http.client.HTTPMessage()
    headers["Authorization"] = f"Bearer {SENTINEL}"
    return [
        (e.PyJWKClientConnectionError(SENTINEL), JWKS_UNREACHABLE),
        (e.PyJWKClientError(SENTINEL), JWKS_NO_KEY),
        (e.PyJWKSetError(SENTINEL), JWKS_KEY_SET),
        (e.PyJWKError(SENTINEL), JWKS_KEY_SET),
        (e.InvalidKeyError(SENTINEL), JWKS_KEY_SET),
        (e.DecodeError(SENTINEL), MALFORMED),
        (urllib.error.URLError(SENTINEL), JWKS_UNREACHABLE),
        (
            urllib.error.HTTPError(
                f"https://x.invalid/?t={SENTINEL}", 401, SENTINEL, headers, None
            ),
            JWKS_UNREACHABLE,
        ),
        (ConnectionResetError(SENTINEL), JWKS_UNREACHABLE),
        (http.client.IncompleteRead(SENTINEL.encode()), JWKS_UNREACHABLE),
        (http.client.InvalidURL(SENTINEL), JWKS_URL_INVALID),
        (json.JSONDecodeError(SENTINEL, SENTINEL, 0), JWKS_NOT_JSON),
        (UnicodeDecodeError("utf-8", SENTINEL.encode(), 0, 1, SENTINEL), JWKS_NOT_JSON),
        (ValueError(SENTINEL), JWKS_KEY_SET),
        (TypeError(SENTINEL), JWKS_KEY_SET),
        (AttributeError(SENTINEL), JWKS_KEY_SET),
    ]


@pytest.mark.parametrize(
    ("error", "expected"),
    _retrieval_errors(),
    ids=lambda v: type(v).__name__ if isinstance(v, BaseException) else "",
)
def test_jwks_retrieval_errors_are_sanitised(
    monkeypatch: pytest.MonkeyPatch, keys: KeyPair, error: BaseException, expected: str
) -> None:
    def raiser(self: jwt.PyJWKClient, token: str) -> None:
        raise error

    monkeypatch.setattr(jwt.PyJWKClient, "get_signing_key_from_jwt", raiser)
    result = run("--verify", "--jwks", JWKS_URL, keys.sign(valid_claims()))
    assert result.stderr == expected
    assert_no_leak(result, SENTINEL)


def _verification_errors() -> list[tuple[BaseException, str]]:
    from jwt import exceptions as e

    return [
        (e.ExpiredSignatureError(SENTINEL), "Signature has expired"),
        (
            e.InvalidAudienceError(SENTINEL),
            "Invalid audience: the token's audience does not match --aud",
        ),
        (
            e.InvalidIssuerError(SENTINEL),
            "Invalid issuer: the token's issuer does not match --iss",
        ),
        (
            e.ImmatureSignatureError(SENTINEL),
            "The token is not yet valid (nbf or iat is in the future)",
        ),
        (
            e.InvalidIssuedAtError(SENTINEL),
            "The token's issued-at (iat) claim is invalid",
        ),
        (e.InvalidSignatureError(SENTINEL), "Signature verification failed"),
        (
            e.InvalidAlgorithmError(SENTINEL),
            "The token's algorithm is not allowed for JWKS verification",
        ),
        (
            e.MissingRequiredClaimError(SENTINEL),
            "The token is missing a required claim",
        ),
        (e.DecodeError(SENTINEL), MALFORMED.removeprefix("Error: ").rstrip("\n")),
        (e.InvalidTokenError(SENTINEL), "Invalid token"),
        (e.PyJWTError(SENTINEL), "The token could not be decoded or verified"),
    ]


@pytest.mark.parametrize(
    ("error", "message"),
    _verification_errors(),
    ids=lambda v: type(v).__name__ if isinstance(v, BaseException) else "",
)
def test_verification_errors_are_sanitised(
    monkeypatch: pytest.MonkeyPatch,
    keys: KeyPair,
    jwks: dict[str, Any],
    error: BaseException,
    message: str,
) -> None:
    def raiser(*args: object, **kwargs: object) -> None:
        raise error

    monkeypatch.setattr(jwt, "decode", raiser)
    result = run(
        "--verify", "--jwks", JWKS_URL, "--aud", "a", keys.sign(valid_claims())
    )
    assert result.stderr == f"Error: {message}\n"
    assert_no_leak(result, SENTINEL)


def test_token_with_sentinel_is_not_echoed() -> None:
    token = f"{SENTINEL}.{SENTINEL}.{SENTINEL}"
    result = run(token)
    assert result.stderr == MALFORMED
    assert_no_leak(result, SENTINEL)


# ---- unexpected errors and debug diagnostics --------------------------------


def _inject_defect(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(token: str) -> tuple[dict[str, Any], dict[str, Any]]:
        raise RuntimeError(f"internal defect {SENTINEL}")

    monkeypatch.setattr(jwt_util, "decode_no_verify", broken)


def test_unexpected_error_is_sanitised_at_the_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _inject_defect(monkeypatch)
    result = run(unsigned({"sub": "x"}), env={"JWT_DECODE_DEBUG": ""})
    assert result.stderr == (
        "Error: Unexpected internal error (RuntimeError). Set JWT_DECODE_DEBUG=1 "
        "to show a traceback, which may include sensitive data.\n"
    )
    assert_no_leak(result, SENTINEL)
    assert isinstance(result.exception, SystemExit)
    assert result.exception.__context__ is None or SENTINEL not in str(
        result.exception.__context__
    )


@pytest.mark.parametrize("value", ["0", "true", "yes", " 1"])
def test_debug_requires_exactly_one(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    _inject_defect(monkeypatch)
    result = run(unsigned({"sub": "x"}), env={"JWT_DECODE_DEBUG": value})
    assert "Unexpected internal error (RuntimeError)" in result.stderr
    assert_no_leak(result, SENTINEL)


def test_debug_reraises_unexpected_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    _inject_defect(monkeypatch)
    result = run(unsigned({"sub": "x"}), env={"JWT_DECODE_DEBUG": "1"})
    assert isinstance(result.exception, RuntimeError)
    assert SENTINEL in str(result.exception)


def test_debug_shows_cause_of_expected_failure() -> None:
    result = run("not.a.jwt", env={"JWT_DECODE_DEBUG": "1"})
    assert result.exit_code == 1
    assert "Traceback" in result.stderr
    assert "jwt.exceptions.DecodeError" in result.stderr
    assert result.stderr.endswith(MALFORMED)


def test_application_functions_propagate_unexpected_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Defective:
        def __int__(self) -> int:
            raise RuntimeError(SENTINEL)

    with pytest.raises(RuntimeError, match=SENTINEL):
        jwt_util.format_timestamp_fields({"exp": Defective()})

    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError(SENTINEL)

    monkeypatch.setattr(jwt, "decode", broken)
    with pytest.raises(RuntimeError, match=SENTINEL):
        jwt_util.decode_no_verify(unsigned({"sub": "x"}))
