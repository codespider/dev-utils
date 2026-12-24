"""Behavioural tests for the ``jwt-decode`` command.

Tokens are synthetic. The RSA key pair is generated in memory for each test
module and never written to disk. Every URL uses the reserved ``.invalid``
top-level domain.

JWKS retrieval is simulated below the standard library's HTTP client by
``FakeHTTPSConnection``, so the real urllib handler chain and ``http.client``
response parsing run while no socket is ever opened. An autouse network guard
records and refuses any real resolution or connection attempt and fails the
test at teardown if one was made, even when the application caught the error.
"""

from __future__ import annotations

import base64
import contextlib
import http.client
import io
import json
import os
import re
import socket
import ssl
import time
import types
import urllib.error
import urllib.request
import warnings
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

import jwt
import pytest
from click.testing import CliRunner
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jwt.algorithms import ECAlgorithm, RSAAlgorithm
from jwt.warnings import InsecureKeyLengthWarning

import jwt_util

JWKS_URL = "https://jwks.example.invalid/keys"
ISSUER = "https://issuer.example.invalid"
TIME_CLAIMS = ("iat", "exp", "nbf", "auth_time")
WARNING_LINE = "WARNING: Signature not verified. Do not trust these claims.\n"
SENTINEL = "s3ntinel-7f3a9c"


# ---- helpers ---------------------------------------------------------------


@dataclass
class Result:
    exit_code: int
    stdout: str
    stderr: str
    exception: BaseException | None


def run(
    *args: str,
    input: str | bytes | IO[bytes] | None = None,
    env: Mapping[str, str] | None = None,
    color: bool = False,
) -> Result:
    result = CliRunner().invoke(
        jwt_util.cli, list(args), input=input, env=env, color=color
    )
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
    assert "WARNING" not in result.stderr
    for secret in secrets:
        assert secret not in result.stderr


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def raw_token(header: dict[str, Any], claims: Any, signature: bytes = b"sig") -> str:
    """A token with an arbitrary header and an unverifiable signature."""
    parts = (json.dumps(header).encode(), json.dumps(claims).encode(), signature)
    return ".".join(b64url(part) for part in parts)


@dataclass(frozen=True)
class KeyPair:
    private: rsa.RSAPrivateKey | ec.EllipticCurvePrivateKey
    jwk: dict[str, Any]

    def sign(
        self,
        payload: Any,
        kid: str | None = "k1",
        *,
        alg: str = "RS256",
        headers: dict[str, Any] | None = None,
    ) -> str:
        """Sign any JSON payload, including claims PyJWT refuses to encode."""
        all_headers = dict(headers or {})
        if kid is not None:
            all_headers["kid"] = kid
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", InsecureKeyLengthWarning)
            return jwt.PyJWS().encode(
                json.dumps(payload).encode(),
                self.private,
                algorithm=alg,
                headers=all_headers or None,
            )


def _rsa_pair(bits: int = 2048, **members: Any) -> KeyPair:
    private = rsa.generate_private_key(public_exponent=65537, key_size=bits)
    jwk = RSAAlgorithm.to_jwk(private.public_key(), as_dict=True)
    jwk.update(members)
    return KeyPair(private, jwk)


@pytest.fixture(scope="module")
def keys() -> KeyPair:
    return _rsa_pair(kid="k1", use="sig", alg="RS256")


@pytest.fixture(scope="module")
def other_keys() -> KeyPair:
    return _rsa_pair(kid="k1")


@pytest.fixture(scope="module")
def short_keys() -> KeyPair:
    return _rsa_pair(1024, kid="k1")


@pytest.fixture(scope="module")
def ec_keys() -> KeyPair:
    private = ec.generate_private_key(ec.SECP256R1())
    jwk = ECAlgorithm.to_jwk(private.public_key(), as_dict=True)
    jwk.update(kid="k1")
    return KeyPair(private, jwk)


# ---- network isolation and simulated HTTPS -----------------------------------


@pytest.fixture(autouse=True)
def network_guard(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Refuse and record every real network attempt; fail at teardown if any.

    Raising alone is not enough: the command's error handling would turn the
    refusal into an ordinary ``Error:`` line and a failure-path test could
    still pass. The recorded attempts are therefore asserted after the test.

    Proxy configuration is isolated too: inherited ``*_proxy`` variables are
    removed, and urllib is prevented from reading the operating system's
    proxy settings (``_scproxy`` on macOS), so tests behave identically on
    every machine. Proxy tests set the variables they need explicitly.
    """
    attempts: list[str] = []

    def refuse(name: str) -> Callable[..., Any]:
        def blocked(*args: object, **kwargs: object) -> Any:
            attempts.append(name)
            raise OSError(f"network access blocked by the test guard ({name})")

        return blocked

    monkeypatch.setattr(socket, "getaddrinfo", refuse("getaddrinfo"))
    monkeypatch.setattr(socket, "gethostbyname", refuse("gethostbyname"))
    monkeypatch.setattr(socket, "create_connection", refuse("create_connection"))
    monkeypatch.setattr(socket.socket, "connect", refuse("socket.connect"))
    monkeypatch.setattr(socket.socket, "connect_ex", refuse("socket.connect_ex"))
    for name in list(os.environ):
        if name.lower().endswith("_proxy"):
            monkeypatch.delenv(name)
    monkeypatch.setattr(
        urllib.request, "getproxies", urllib.request.getproxies_environment
    )
    bypass_environment = urllib.request.proxy_bypass_environment  # type: ignore[attr-defined]
    monkeypatch.setattr(urllib.request, "proxy_bypass", bypass_environment)
    yield attempts
    assert attempts == [], f"real network access was attempted: {attempts}"


TUNNEL_OK = b"HTTP/1.1 200 Connection established\r\n\r\n"


def http_response(
    body: bytes = b"",
    *,
    status: int = 200,
    reason: str = "OK",
    headers: Mapping[str, str] | None = None,
    content_length: int | None = -1,
    chunked: bool = False,
) -> bytes:
    """Build raw HTTP/1.1 response bytes.

    ``content_length=-1`` declares the true body length, ``None`` omits the
    header (close-delimited body), and any other value is declared verbatim,
    so a test can understate or overstate the size.
    """
    lines = [f"HTTP/1.1 {status} {reason}"]
    lines += [f"{name}: {value}" for name, value in (headers or {}).items()]
    if chunked:
        lines.append("Transfer-Encoding: chunked")
        size = 65536
        parts = [body[i : i + size] for i in range(0, len(body), size)]
        payload = b"".join(b"%x\r\n%s\r\n" % (len(p), p) for p in parts) + b"0\r\n\r\n"
    else:
        if content_length is not None:
            declared = len(body) if content_length == -1 else content_length
            lines.append(f"Content-Length: {declared}")
        lines.append("Connection: close")
        payload = body
    return ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + payload


@dataclass
class Reply:
    """What the simulated server does for one connection."""

    raw: bytes = b""
    connect_error: BaseException | None = None
    #: Raised once ``raw`` is exhausted, instead of end-of-file.
    read_error: BaseException | None = None
    tunnel: bytes = TUNNEL_OK


class _ReplyStream(io.RawIOBase):
    def __init__(self, data: bytes, error: BaseException | None) -> None:
        self._data = memoryview(data)
        self._error = error
        self.consumed = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        if not self._data:
            if self._error is not None:
                raise self._error
            return 0
        size = min(len(buffer), len(self._data))
        buffer[:size] = self._data[:size]
        self._data = self._data[size:]
        self.consumed += size
        return size


class FakeSocket:
    """A socket stand-in: records what is sent and serves canned bytes.

    Each ``makefile`` call returns a reader over the next queued chunk, so a
    proxy's ``CONNECT`` reply and the HTTP response are read separately, as
    they would be on a real connection.
    """

    def __init__(self, chunks: list[tuple[bytes, BaseException | None]]) -> None:
        self._chunks = chunks
        self.sent = bytearray()
        self.closed = False
        self.readers: list[io.BufferedReader[_ReplyStream]] = []

    def sendall(self, data: bytes) -> None:
        self.sent += data

    def makefile(self, mode: str = "rb", *args: object, **kwargs: object) -> Any:
        data, error = self._chunks.pop(0) if self._chunks else (b"", None)
        reader = io.BufferedReader(_ReplyStream(data, error))
        self.readers.append(reader)
        return reader

    def close(self) -> None:
        self.closed = True


@dataclass
class FakeNetwork:
    """Records every simulated HTTPS connection and serves configured replies."""

    responder: Callable[[], Reply] = Reply
    connections: list[FakeHTTPSConnection] = field(default_factory=list)

    def serve(self, reply: Reply) -> None:
        self.responder = lambda: reply

    def serve_body(self, body: bytes, **kwargs: Any) -> None:
        self.serve(Reply(http_response(body, **kwargs)))

    def serve_json(self, document: Any) -> None:
        self.serve_body(json.dumps(document).encode())

    @property
    def requests(self) -> list[str]:
        """The request heads sent over all connections, excluding CONNECT."""
        heads = []
        for conn in self.connections:
            for head in bytes(conn.fake_socket.sent).split(b"\r\n\r\n"):
                if head and not head.startswith(b"CONNECT "):
                    heads.append(head.decode("latin-1"))
        return heads


class FakeHTTPSConnection(http.client.HTTPSConnection):
    """``HTTPSConnection`` that never touches the network.

    The ``https`` fixture makes urllib's ``HTTPSHandler`` open this class
    instead of the real one, so the real handler chain, connection set-up,
    request serialisation, proxy tunnelling and response parsing all run.
    Only ``connect`` is replaced: it records the TLS settings the real class
    would apply, then installs a ``FakeSocket``.
    """

    network: FakeNetwork

    def connect(self) -> None:
        conn: Any = self  # private http.client attributes are untyped
        self.network.connections.append(self)
        reply = self.network.responder()
        self.fake_socket = FakeSocket([])
        if reply.connect_error is not None:
            raise reply.connect_error
        tunnel_host: str | None = conn._tunnel_host
        self.server_hostname: str = tunnel_host or self.host
        self.tls_context: ssl.SSLContext = conn._context
        chunks: list[tuple[bytes, BaseException | None]] = [
            (reply.raw, reply.read_error)
        ]
        if tunnel_host:
            chunks.insert(0, (reply.tunnel, None))
        self.fake_socket = FakeSocket(chunks)
        conn.sock = self.fake_socket
        if tunnel_host:
            conn._tunnel()

    @property
    def tunnel_host(self) -> str | None:
        conn: Any = self
        host: str | None = conn._tunnel_host
        return host

    @property
    def response_closed(self) -> bool:
        """Whether the reader for the HTTP response (not CONNECT) was closed."""
        return self.fake_socket.readers[-1].closed

    @property
    def bytes_received(self) -> int:
        """How many response bytes (not CONNECT) were taken from the server."""
        stream: _ReplyStream = self.fake_socket.readers[-1].raw
        return stream.consumed


@pytest.fixture
def https(monkeypatch: pytest.MonkeyPatch) -> FakeNetwork:
    """Route every urllib HTTPS connection to a ``FakeNetwork``.

    ``http.client.HTTPSConnection`` itself is not replaced, because its
    ``__init__`` calls ``super(HTTPSConnection, self)`` through the module
    global. Instead ``HTTPSHandler.https_open`` is given the subclass, exactly
    as the standard library does with the real class.
    """
    network = FakeNetwork()

    class Connection(FakeHTTPSConnection):
        pass

    Connection.network = network

    def https_open(
        handler: urllib.request.HTTPSHandler, req: urllib.request.Request
    ) -> http.client.HTTPResponse:
        context: ssl.SSLContext = handler._context  # type: ignore[attr-defined]
        response: http.client.HTTPResponse = handler.do_open(
            Connection, req, context=context
        )
        return response

    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", https_open)
    return network


@pytest.fixture
def jwks(https: FakeNetwork, keys: KeyPair) -> dict[str, Any]:
    """Serve a JWKS containing the test key; the dict may be edited by a test."""
    document: dict[str, Any] = {"keys": [keys.jwk]}
    https.responder = lambda: Reply(http_response(json.dumps(document).encode()))
    return document


def test_network_guard_refuses_and_records(network_guard: list[str]) -> None:
    for attempt in (
        lambda: socket.getaddrinfo("jwks.example.invalid", 443),
        lambda: socket.create_connection(("192.0.2.1", 443)),
        lambda: urllib.request.urlopen("https://jwks.example.invalid/keys"),
    ):
        with pytest.raises(OSError):
            attempt()
    assert network_guard == ["getaddrinfo", "create_connection", "create_connection"]
    network_guard.clear()  # the attempts above were deliberate


def test_network_guard_isolates_proxy_configuration() -> None:
    assert not [name for name in os.environ if name.lower().endswith("_proxy")]
    assert urllib.request.getproxies() == {}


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
        "--verify ",
        "--no-verify ",
        "--jwks",
        "--aud",
        "--iss",
        "--raw / --pretty-time",
    ):
        assert option in result.stdout
    # Two independent flags, so that giving both can be detected (D3).
    assert "--verify / --no-verify" not in result.stdout
    help_text = " ".join(result.stdout.split())
    for option in ("--jwks", "--aud", "--iss"):
        assert re.search(rf"{option} TEXT [^;]*; requires --verify\.", help_text)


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
    assert result.stderr == WARNING_LINE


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
    keys: KeyPair, https: FakeNetwork
) -> None:
    token = keys.sign(valid_claims(exp=int(time.time()) - 600))
    result = run(token)
    assert result.exit_code == 0, result
    assert payload_of(result.stdout)["sub"] == "user-1"
    assert https.connections == []


def test_explicit_no_verify(https: FakeNetwork) -> None:
    result = run("--no-verify", unsigned({"sub": "x"}))
    assert result.exit_code == 0, result
    assert result.stderr == WARNING_LINE
    assert https.connections == []


# ---- verification option validation ------------------------------------------


class RecordingStdin(io.BytesIO):
    """Piped standard input that reports whether the command consumed any of it.

    ``CliRunner`` probes the stream with ``read(0)``, so the position, not the
    number of calls, shows whether the token input was read.
    """

    _consumed_at_close = False

    def close(self) -> None:
        if not self.closed:
            self._consumed_at_close = self.tell() > 0
        super().close()

    @property
    def consumed(self) -> bool:
        return self._consumed_at_close if self.closed else self.tell() > 0


def test_recording_stdin_detects_consumed_input() -> None:
    stdin = RecordingStdin(unsigned({"sub": "x"}).encode())
    assert run(input=stdin).exit_code == 0
    assert stdin.consumed


def assert_usage_error(result: Result, *secrets: str) -> None:
    """Exit 2, nothing on stdout, a Click usage error, no leaked values."""
    assert result.exit_code == 2, result
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    assert "WARNING" not in result.stderr
    for secret in secrets:
        assert secret not in result.stderr


CONFLICT = (
    "Error: --verify and --no-verify cannot be used together. Use --verify "
    "--jwks URL to verify, or --no-verify (the default) to inspect.\n"
)


@pytest.mark.parametrize(
    "args",
    [
        ["--verify", "--no-verify"],
        ["--no-verify", "--verify"],
        ["--no-verify", "--verify", "--jwks", JWKS_URL],
        ["--verify", "--jwks", JWKS_URL, "--no-verify"],
        ["--verify", "--no-verify", "--aud", SENTINEL],
        ["--no-verify", "--jwks", JWKS_URL, "--iss", SENTINEL, "--verify"],
    ],
    ids=[
        "verify-first",
        "no-verify-first",
        "no-verify-first-with-jwks",
        "verify-first-with-jwks",
        "with-aud",
        "with-jwks-and-iss",
    ],
)
def test_conflicting_verification_flags_are_rejected(
    https: FakeNetwork, args: list[str]
) -> None:
    stdin = RecordingStdin(unsigned({"sub": "x"}).encode())
    result = run(*args, input=stdin)
    assert_usage_error(result, SENTINEL)
    assert result.stderr.endswith(CONFLICT)
    assert not stdin.consumed
    assert https.connections == []


def test_conflicting_flags_with_positional_token(https: FakeNetwork) -> None:
    token = unsigned({"sub": SENTINEL})
    result = run("--verify", "--no-verify", token)
    assert_usage_error(result, SENTINEL, token)
    assert result.stderr.endswith(CONFLICT)


@pytest.mark.parametrize(
    ("args", "named"),
    [
        (
            ["--aud", SENTINEL],
            "--aud requires --verify. Add --verify --jwks URL, or remove it.",
        ),
        (
            ["--iss", SENTINEL],
            "--iss requires --verify. Add --verify --jwks URL, or remove it.",
        ),
        (
            ["--jwks", f"{JWKS_URL}?t={SENTINEL}"],
            "--jwks requires --verify. Add --verify --jwks URL, or remove it.",
        ),
        (
            ["--iss", SENTINEL, "--aud", SENTINEL, "--jwks", JWKS_URL],
            "--jwks, --aud, --iss require --verify. Add --verify --jwks URL, "
            "or remove them.",
        ),
        (
            ["--no-verify", "--aud", SENTINEL],
            "--aud requires --verify. Add --verify --jwks URL, or remove it.",
        ),
        (
            ["--no-verify", "--jwks", JWKS_URL],
            "--jwks requires --verify. Add --verify --jwks URL, or remove it.",
        ),
    ],
    ids=["aud", "iss", "jwks", "all", "no-verify-aud", "no-verify-jwks"],
)
def test_verification_options_require_verify(
    https: FakeNetwork, args: list[str], named: str
) -> None:
    stdin = RecordingStdin(unsigned({"sub": "x"}).encode())
    result = run(*args, input=stdin)
    assert_usage_error(result, SENTINEL)
    assert result.stderr.endswith(f"Error: {named}\n")
    assert not stdin.consumed
    assert https.connections == []


def test_verification_options_rejected_with_positional_token(
    https: FakeNetwork,
) -> None:
    result = run("--aud", "example", unsigned({"aud": "example"}))
    assert_usage_error(result)
    assert "--aud" in result.stderr and "--verify" in result.stderr


@pytest.mark.parametrize(
    ("args", "option"),
    [
        (["--verify", "--jwks", JWKS_URL, "--aud", ""], "--aud"),
        (["--verify", "--jwks", JWKS_URL, "--aud", "   "], "--aud"),
        (["--verify", "--jwks", ""], "--jwks"),
        (["--verify", "--jwks", " \t"], "--jwks"),
        (["--verify", "--jwks", JWKS_URL, "--iss", ""], "--iss"),
        (["--verify", "--jwks", JWKS_URL, "--iss", ISSUER, "--iss", " "], "--iss"),
    ],
    ids=[
        "aud-empty",
        "aud-spaces",
        "jwks-empty",
        "jwks-whitespace",
        "iss-empty",
        "one-iss-blank",
    ],
)
def test_blank_option_values_are_usage_errors(
    https: FakeNetwork, args: list[str], option: str
) -> None:
    stdin = RecordingStdin(unsigned({"sub": "x"}).encode())
    result = run(*args, input=stdin)
    assert_usage_error(result)
    assert result.stderr.endswith(
        f"Error: Invalid value for '{option}': must not be empty\n"
    )
    assert not stdin.consumed
    assert https.connections == []


# ---- parse-time usage errors never echo values --------------------------------

EXTRA_ARGUMENTS = (
    "Error: Got unexpected extra arguments (not shown). Pass at most one TOKEN "
    "argument, or use --file or standard input.\n"
)
NO_SUCH_OPTION = "Error: No such option (not shown)."
CANNOT_OPEN = "Error: Invalid value for '--file': cannot open the file: "


def assert_parse_error(result: Result, *secrets: str) -> None:
    """Exit 2 and no secret in stdout or stderr, each checked on its own."""
    assert_usage_error(result, *secrets)
    for secret in secrets:
        assert secret not in result.stdout
    assert result.stderr.count("Error:") == 1, result.stderr


def _sentinel_token() -> str:
    return unsigned({"sub": SENTINEL})


@pytest.mark.parametrize(
    "args",
    [
        ["TOKEN", SENTINEL],
        [SENTINEL, f"{SENTINEL}-second"],
        ["TOKEN", SENTINEL, f"{SENTINEL}-third"],
        ["--raw", "TOKEN", SENTINEL],
        ["TOKEN", "--raw", SENTINEL],
        ["--verify", "--jwks", JWKS_URL, "TOKEN", SENTINEL],
        ["--aud", "my", SENTINEL, "TOKEN"],
        ["--", "TOKEN", f"--{SENTINEL}"],
    ],
    ids=[
        "after-token",
        "two-sentinels",
        "three-arguments",
        "after-option",
        "between-options",
        "with-verify",
        "unquoted-option-value",
        "after-double-dash",
    ],
)
def test_extra_arguments_are_not_echoed(https: FakeNetwork, args: list[str]) -> None:
    token = _sentinel_token()
    stdin = RecordingStdin(token.encode())
    result = run(*(token if a == "TOKEN" else a for a in args), input=stdin)
    assert_parse_error(result, SENTINEL, token)
    assert result.stderr.endswith(EXTRA_ARGUMENTS)
    assert not stdin.consumed
    assert https.connections == []


def test_extra_arguments_are_not_echoed_in_debug_mode() -> None:
    plain = run(_sentinel_token(), SENTINEL)
    debug = run(_sentinel_token(), SENTINEL, env={jwt_util.DEBUG_ENV: "1"})
    assert_parse_error(debug, SENTINEL)
    assert (debug.stdout, debug.stderr) == (plain.stdout, plain.stderr)


def _unopenable(tmp_path: Path, kind: str) -> tuple[Path, str]:
    """A ``--file`` path containing the sentinel and the expected reason."""
    if kind == "missing":
        return tmp_path / f"{SENTINEL}.jwt", "No such file or directory"
    if kind == "missing-directory":
        return tmp_path / SENTINEL / "token.jwt", "No such file or directory"
    if kind == "directory":
        (tmp_path / SENTINEL).mkdir()
        return tmp_path / SENTINEL, "Is a directory"
    if kind == "unreadable":
        path = tmp_path / f"{SENTINEL}.jwt"
        path.write_text(_sentinel_token())
        path.chmod(0)
        return path, "Permission denied"
    assert kind == "name-too-long"
    return tmp_path / f"{SENTINEL}{'x' * 300}", "File name too long"


@pytest.mark.parametrize(
    "kind",
    ["missing", "missing-directory", "directory", "unreadable", "name-too-long"],
)
def test_unopenable_file_path_is_not_echoed(
    tmp_path: Path, https: FakeNetwork, kind: str
) -> None:
    path, reason = _unopenable(tmp_path, kind)
    result = run("--file", str(path))
    assert_parse_error(result, SENTINEL, str(path), path.name)
    assert result.stderr.endswith(f"{CANNOT_OPEN}{reason}\n")
    assert https.connections == []


def test_unopenable_file_with_verify_is_not_echoed(
    tmp_path: Path, https: FakeNetwork
) -> None:
    path = tmp_path / f"{SENTINEL}.jwt"
    result = run("--verify", "--jwks", JWKS_URL, "--file", str(path))
    assert_parse_error(result, SENTINEL, str(path))
    assert result.stderr.endswith(f"{CANNOT_OPEN}No such file or directory\n")
    assert https.connections == []


@pytest.mark.parametrize(
    ("args", "suggestion"),
    [
        ([f"--{SENTINEL}"], ""),
        ([f"-{SENTINEL}"], ""),
        ([f"--{SENTINEL}=value", "TOKEN"], ""),
        ([f"--jwk=https://user:{SENTINEL}@idp.example.invalid/"], "--jwks"),
        (["--verify", "--jwks", JWKS_URL, f"--audience={SENTINEL}"], "--aud"),
        (["TOKEN", f"-x{SENTINEL}"], ""),
        ([f"-{SENTINEL}", "TOKEN"], ""),
    ],
    ids=[
        "long",
        "short",
        "long-with-value",
        "typo-with-credentials",
        "typo-with-value",
        "short-after-token",
        "token-like-option",
    ],
)
def test_unknown_options_are_not_echoed(
    https: FakeNetwork, args: list[str], suggestion: str
) -> None:
    token = _sentinel_token()
    result = run(*(token if a == "TOKEN" else a for a in args))
    assert_parse_error(result, SENTINEL, token)
    message = result.stderr.splitlines()[-1]
    assert message.startswith(NO_SUCH_OPTION), message
    assert suggestion in message
    assert https.connections == []


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (
            [f"--verify={SENTINEL}", "TOKEN"],
            "Error: Option '--verify' does not take a value.\n",
        ),
        (
            ["TOKEN", f"--raw={SENTINEL}"],
            "Error: Option '--raw' does not take a value.\n",
        ),
        (
            [f"--no-verify={SENTINEL}"],
            "Error: Option '--no-verify' does not take a value.\n",
        ),
        (["TOKEN", "--aud"], "Error: Option '--aud' requires an argument.\n"),
        (
            ["--verify", "TOKEN", "--jwks"],
            "Error: Option '--jwks' requires an argument.\n",
        ),
    ],
    ids=["verify-value", "raw-value", "no-verify-value", "aud-missing", "jwks-missing"],
)
def test_option_misuse_names_only_the_option(
    https: FakeNetwork, args: list[str], message: str
) -> None:
    token = _sentinel_token()
    result = run(*(token if a == "TOKEN" else a for a in args))
    assert_parse_error(result, SENTINEL, token)
    assert result.stderr.endswith(message)
    assert https.connections == []


def test_successful_invocations_are_unchanged_by_parsing(tmp_path: Path) -> None:
    token = unsigned({"sub": "parsed"})
    path = tmp_path / "token.jwt"
    path.write_text(token)
    expected = run(token)
    assert expected.exit_code == 0, expected
    for args, stdin in (
        (["--", token], None),
        (["--raw", "--pretty-time", token], None),
        (["--file", str(path)], None),
        (["--file", "-"], token),
        ([], token),
    ):
        result = run(*args, input=stdin)
        assert (result.exit_code, result.stdout, result.stderr) == (
            0,
            expected.stdout,
            WARNING_LINE,
        ), args


def test_issuer_prefix_does_not_match(keys: KeyPair, jwks: dict[str, Any]) -> None:
    token = keys.sign(valid_claims())
    result = run(
        "--verify", "--jwks", JWKS_URL, "--aud", "a", "--iss", ISSUER[:-8], token
    )
    assert (
        result.stderr
        == "Error: Invalid issuer: the token's issuer does not match --iss\n"
    )
    assert result.exit_code == 1


def _expected_rendering(token: str, *, raw: bool = False) -> str:
    """The unchanged stdout rendering, built from the existing functions."""
    header, payload = jwt_util.decode_no_verify(token)
    if not raw:
        payload = jwt_util.format_timestamp_fields(payload)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        jwt_util.pretty_print_jwt(header, payload)
    return out.getvalue()


INSPECTED = {"sub": "warn", "exp": 1700000000, "nested": {"a": [1, None]}}


@pytest.mark.parametrize(
    ("args", "stdin", "raw"),
    [
        ([], None, False),
        (["--no-verify"], None, False),
        (["--file", "{file}"], None, False),
        ([], "{token}", False),
        (["--raw"], None, True),
        (["--pretty-time"], None, False),
    ],
    ids=["default", "no-verify", "file", "stdin", "raw", "pretty-time"],
)
def test_inspection_warns_once_on_stderr(
    tmp_path: Path, https: FakeNetwork, args: list[str], stdin: str | None, raw: bool
) -> None:
    token = unsigned(INSPECTED)
    token_file = tmp_path / "token.jwt"
    token_file.write_text(token)
    argv = [a.format(file=token_file) for a in args]
    if stdin is None and "--file" not in args:
        argv.append(token)
    result = run(*argv, input=stdin.format(token=token) if stdin else None)
    assert result.exit_code == 0, result
    assert result.stderr == WARNING_LINE
    assert result.stdout == _expected_rendering(token, raw=raw)
    assert https.connections == []


def test_warning_is_plain_text() -> None:
    assert jwt_util.WARNING_UNVERIFIED + "\n" == WARNING_LINE
    result = run(unsigned({"sub": "x"}), color=True)
    assert result.stderr == WARNING_LINE
    assert "\x1b" not in result.stderr


def test_expired_and_unsigned_tokens_are_inspected_with_warning(
    keys: KeyPair,
) -> None:
    for token in (
        keys.sign(valid_claims(exp=int(time.time()) - 600)),
        unsigned(valid_claims()),
    ):
        result = run(token)
        assert result.exit_code == 0, result
        assert result.stderr == WARNING_LINE


@pytest.mark.parametrize(
    ("args", "stdin"),
    [
        (["abc"], None),
        (["not.a.jwt"], None),
        ([], ""),
        (["--help"], None),
        (["-h"], None),
    ],
    ids=["malformed", "malformed-segments", "missing-input", "help", "h"],
)
def test_no_warning_without_successful_inspection(
    args: list[str], stdin: str | None
) -> None:
    result = run(*args, input=stdin)
    assert "WARNING" not in result.stderr
    assert "WARNING" not in result.stdout


def test_no_warning_for_undecodable_file(tmp_path: Path) -> None:
    token_file = tmp_path / "token.jwt"
    token_file.write_bytes(b"\xff\xfe not utf-8")
    result = run("--file", str(token_file))
    assert result.exit_code == 1
    assert "WARNING" not in result.stderr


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
    assert result.stderr == ""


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
        ConnectionRefusedError("connection refused"),
        TimeoutError("timed out"),
    ],
    ids=["connection-refused", "timeout"],
)
def test_unavailable_jwks_endpoint(
    https: FakeNetwork, keys: KeyPair, error: Exception
) -> None:
    https.serve(Reply(connect_error=error))
    token = keys.sign(valid_claims())
    assert_expected_failure(run("--verify", "--jwks", JWKS_URL, token), token)
    assert https.connections


def test_non_json_jwks_response(https: FakeNetwork, keys: KeyPair) -> None:
    https.serve_body(b"<html>not json</html>")
    token = keys.sign(valid_claims())
    assert_expected_failure(run("--verify", "--jwks", JWKS_URL, token), token)


# ---- sanitised error messages ----------------------------------------------

MALFORMED = (
    "Error: Malformed token: expected three base64url-encoded segments "
    "with a JSON header and payload\n"
)
URL_CHARS = "Error: Invalid --jwks URL: it contains characters that are not allowed\n"
URL_MALFORMED = "Error: Invalid --jwks URL: it is malformed\n"
URL_SCHEME = "Error: Invalid --jwks URL: only https:// URLs are supported\n"
URL_USERINFO = (
    "Error: Invalid --jwks URL: it must not contain a user name or password\n"
)
URL_HOST = "Error: Invalid --jwks URL: it must include a host\n"
URL_IPV6 = (
    "Error: Invalid --jwks URL: IPv6 addresses must be valid, in brackets "
    "and without a zone ID\n"
)
URL_PORT = "Error: Invalid --jwks URL: the port is invalid\n"
URL_FRAGMENT = "Error: Invalid --jwks URL: it must not contain a fragment (#)\n"
JWKS_UNREACHABLE = (
    "Error: Could not retrieve the JWKS from the --jwks URL "
    "(connection failed, timed out or returned an HTTP error)\n"
)
JWKS_NOT_JSON = "Error: The JWKS response is not valid JSON\n"
JWKS_KEY_SET = "Error: The JWKS response does not contain a usable key set\n"
ALGORITHM = "Error: The token's algorithm is not allowed for JWKS verification\n"
NO_KID = "Error: The token has no key ID (kid), which JWKS verification requires\n"
AMBIGUOUS = (
    "Error: The JWKS contains more than one signing key with the token's key ID (kid)\n"
)
MISMATCH = (
    "Error: The JWKS key for the token's key ID (kid) is not valid for the "
    "token's algorithm\n"
)
KEY_USAGE = (
    "Error: The JWKS key for the token's key ID (kid) has invalid key usage "
    "metadata (use or key_ops)\n"
)
SHORT_KEY = "Error: The JWKS signing key is shorter than the 2048-bit minimum\n"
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


def test_unknown_key_message(
    keys: KeyPair, jwks: dict[str, Any], https: FakeNetwork
) -> None:
    token = keys.sign(valid_claims(), kid="other")
    assert run("--verify", "--jwks", JWKS_URL, token).stderr == JWKS_NO_KEY
    assert len(https.requests) == 1  # no refresh on an unknown kid


def test_unsigned_token_gets_the_algorithm_message(
    jwks: dict[str, Any], https: FakeNetwork
) -> None:
    result = run("--verify", "--jwks", JWKS_URL, unsigned(valid_claims()))
    assert result.stderr == ALGORITHM
    assert https.connections == []


def test_tampered_signature_message(keys: KeyPair, jwks: dict[str, Any]) -> None:
    token = keys.sign(valid_claims())
    other = keys.sign(valid_claims(sub="someone-else"))
    forged = ".".join([*other.split(".")[:2], token.split(".")[2]])
    result = run("--verify", "--jwks", JWKS_URL, "--aud", "a", forged)
    assert result.stderr == "Error: Signature verification failed\n"


def test_disallowed_algorithm_message(jwks: dict[str, Any], https: FakeNetwork) -> None:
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
    assert result.stderr == ALGORITHM
    assert https.connections == []


@pytest.mark.parametrize(
    ("document", "expected"),
    [
        ({"keys": []}, JWKS_KEY_SET),
        ({"nope": 1}, JWKS_KEY_SET),
        ({"keys": {"a": 1}}, JWKS_KEY_SET),
        ({"keys": ["not", "an", "object"]}, JWKS_KEY_SET),
        ({"keys": [{"kty": "RSA", "n": "AA", "e": "AQAB", "kid": "k1"}]}, JWKS_KEY_SET),
        ({"keys": [{"kty": "RSA", "n": 5, "e": "AQAB", "kid": "k1"}]}, JWKS_KEY_SET),
        ({"keys": {}}, JWKS_KEY_SET),
        ({"keys": None}, JWKS_KEY_SET),
        (["top", "level", "list"], JWKS_KEY_SET),
        ("a string", JWKS_KEY_SET),
    ],
    ids=[
        "empty-keys",
        "no-keys-member",
        "keys-not-a-list",
        "keys-not-objects",
        "rsa-invalid-numbers",
        "rsa-non-string-member",
        "keys-empty-object",
        "keys-null",
        "not-an-object",
        "string",
    ],
)
def test_malformed_jwks_messages(
    https: FakeNetwork, keys: KeyPair, document: Any, expected: str
) -> None:
    https.serve_json(document)
    result = run("--verify", "--jwks", JWKS_URL, keys.sign(valid_claims()))
    assert result.stderr == expected
    assert result.exit_code == 1


def test_non_json_jwks_message(https: FakeNetwork, keys: KeyPair) -> None:
    https.serve_body(f"<html>{SENTINEL}</html>".encode())
    result = run("--verify", "--jwks", JWKS_URL, keys.sign(valid_claims()))
    assert result.stderr == JWKS_NOT_JSON
    assert_no_leak(result, SENTINEL)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (f"https://user:{SENTINEL}@jwks.example.invalid/keys", URL_USERINFO),
        (f"https://jwks.example.invalid:{SENTINEL}/keys", URL_PORT),
        (f"notaurl-{SENTINEL}", URL_SCHEME),
        # urlsplit reads "user" as the scheme, so this is a scheme rejection.
        (f"user:{SENTINEL}@jwks.example.invalid/keys", URL_SCHEME),
    ],
    ids=["password", "non-numeric-port", "no-scheme", "no-scheme-userinfo"],
)
def test_invalid_jwks_url_is_not_echoed(
    https: FakeNetwork, keys: KeyPair, url: str, expected: str
) -> None:
    result = run("--verify", "--jwks", url, keys.sign(valid_claims()))
    assert result.stderr == expected
    assert_no_leak(result, SENTINEL, url)
    assert https.connections == []


@pytest.mark.parametrize(
    ("url", "host", "port", "target"),
    [
        (JWKS_URL, "jwks.example.invalid", 443, "/keys"),
        ("HTTPS://jwks.example.invalid/keys", "jwks.example.invalid", 443, "/keys"),
        (
            "https://jwks.example.invalid:8443/keys?tenant=t",
            "jwks.example.invalid",
            8443,
            "/keys?tenant=t",
        ),
        ("https://192.0.2.1/keys", "192.0.2.1", 443, "/keys"),
        ("https://[2001:db8::1]:8443/keys", "2001:db8::1", 8443, "/keys"),
        ("https://localhost:8443/keys", "localhost", 8443, "/keys"),
    ],
    ids=["host", "upper-scheme", "port-and-query", "ipv4", "ipv6", "localhost"],
)
def test_accepted_jwks_urls_are_requested_exactly(
    keys: KeyPair,
    jwks: dict[str, Any],
    https: FakeNetwork,
    url: str,
    host: str,
    port: int,
    target: str,
) -> None:
    result = run("--verify", "--jwks", url, "--aud", "a", keys.sign(valid_claims()))
    assert result.exit_code == 0, result
    assert [(c.host, c.port) for c in https.connections] == [(host, port)]
    assert https.requests[0].splitlines()[0] == f"GET {target} HTTP/1.1"


H = f"{SENTINEL}.invalid"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (f"http://{H}/keys", URL_SCHEME),
        ("file:///etc/hosts", URL_SCHEME),
        (f"ftp://{H}/keys", URL_SCHEME),
        ("data:,{}", URL_SCHEME),
        (f"{H}/keys", URL_SCHEME),
        ("/keys", URL_SCHEME),
        ("https:///keys", URL_HOST),
        (f"https://:443/{SENTINEL}", URL_HOST),
        (f"https://user@{H}/", URL_USERINFO),
        (f"https://user:pw@{H}/", URL_USERINFO),
        (f"https://@{H}/", URL_USERINFO),
        (f"https://{H}:/", URL_PORT),
        (f"https://{H}:0/", URL_PORT),
        (f"https://{H}:99999/", URL_PORT),
        (f"https://{H}:abc/", URL_PORT),
        (f"https://{H}/k#x", URL_FRAGMENT),
        (f"https://{H}/k#", URL_FRAGMENT),
        (f"https://2001:db8::1/{SENTINEL}", URL_IPV6),
        (f"https://[2001:db8::1%25en0]/{SENTINEL}", URL_IPV6),
        (f"https://[2001:db8::1]x/{SENTINEL}", URL_MALFORMED),
        (f"https://[zz]/{SENTINEL}", URL_MALFORMED),
        (f"https://{H}/k eys", URL_CHARS),
        (f"https://{H}/k\teys", URL_CHARS),
        (f"https://{H}/k\neys", URL_CHARS),
        (f"https://{H}/k\x00eys", URL_CHARS),
        (f"https://{H}/k\x7feys", URL_CHARS),
        (f"https://{H}\\keys", URL_CHARS),
        (f"https://{SENTINEL}.exämple.invalid/keys", URL_CHARS),
    ],
    ids=[
        "http",
        "file",
        "ftp",
        "data",
        "no-scheme",
        "relative",
        "no-host",
        "port-only",
        "user",
        "user-password",
        "empty-userinfo",
        "empty-port",
        "zero-port",
        "port-out-of-range",
        "non-numeric-port",
        "fragment",
        "empty-fragment",
        "unbracketed-ipv6",
        "zoned-ipv6",
        "text-after-ipv6",
        "invalid-ipv6",
        "space",
        "tab",
        "newline",
        "nul",
        "del",
        "backslash",
        "non-ascii-host",
    ],
)
def test_rejected_jwks_urls(https: FakeNetwork, url: str, expected: str) -> None:
    stdin = RecordingStdin(unsigned({"sub": "x"}).encode())
    result = run("--verify", "--jwks", url, input=stdin)
    assert result.stderr == expected
    assert_no_leak(result, SENTINEL, url)
    assert not stdin.consumed
    assert https.connections == []


def test_rejected_jwks_url_with_https_proxy(
    monkeypatch: pytest.MonkeyPatch, https: FakeNetwork
) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.invalid:3128")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example.invalid:3128")
    result = run("--verify", "--jwks", "http://jwks.example.invalid/keys", "abc")
    assert result.stderr == URL_SCHEME
    assert https.connections == []


def test_unreachable_jwks_url_query_is_not_echoed(
    https: FakeNetwork, keys: KeyPair
) -> None:
    url = f"https://jwks.example.invalid/keys?access_token={SENTINEL}"
    https.serve(Reply(connect_error=ConnectionRefusedError(f"cannot reach {url}")))
    result = run("--verify", "--jwks", url, keys.sign(valid_claims()))
    assert result.stderr == JWKS_UNREACHABLE
    assert_no_leak(result, SENTINEL)


def _retrieval_errors() -> list[tuple[Reply, str]]:
    timed_out = "Error: Could not retrieve the JWKS: the request timed out\n"
    tls = (
        "Error: Could not retrieve the JWKS: the server's TLS certificate could "
        "not be verified\n"
    )
    return [
        (Reply(connect_error=ConnectionRefusedError(SENTINEL)), JWKS_UNREACHABLE),
        (Reply(connect_error=ConnectionResetError(SENTINEL)), JWKS_UNREACHABLE),
        (Reply(connect_error=OSError(SENTINEL)), JWKS_UNREACHABLE),
        (Reply(connect_error=TimeoutError(SENTINEL)), timed_out),
        (Reply(connect_error=ssl.SSLCertVerificationError(SENTINEL)), tls),
        (Reply(connect_error=ssl.SSLError(SENTINEL)), JWKS_UNREACHABLE),
        (Reply(read_error=ConnectionResetError(SENTINEL)), JWKS_UNREACHABLE),
        (Reply(read_error=TimeoutError(SENTINEL)), timed_out),
        (
            Reply(
                http_response(b"{", content_length=100),
                read_error=ConnectionResetError(SENTINEL),
            ),
            JWKS_UNREACHABLE,
        ),
        (
            Reply(
                http_response(b"{", content_length=100),
                read_error=ssl.SSLError(SENTINEL),
            ),
            JWKS_UNREACHABLE,
        ),
    ]


@pytest.mark.parametrize(
    ("reply", "expected"),
    _retrieval_errors(),
    ids=lambda v: (
        type(v.connect_error or v.read_error).__name__ if isinstance(v, Reply) else ""
    ),
)
def test_jwks_retrieval_errors_are_sanitised(
    https: FakeNetwork, keys: KeyPair, reply: Reply, expected: str
) -> None:
    https.serve(reply)
    url = f"{JWKS_URL}?access_token={SENTINEL}"
    result = run("--verify", "--jwks", url, keys.sign(valid_claims()))
    assert result.stderr == expected
    assert_no_leak(result, SENTINEL)


@pytest.mark.parametrize(
    "error",
    [
        json.JSONDecodeError(SENTINEL, SENTINEL, 0),
        ValueError(SENTINEL),
        RecursionError(SENTINEL),
    ],
    ids=lambda v: type(v).__name__,
)
def test_jwks_parsing_errors_are_sanitised(
    monkeypatch: pytest.MonkeyPatch,
    https: FakeNetwork,
    keys: KeyPair,
    jwks: dict[str, Any],
    error: BaseException,
) -> None:
    def raiser(*args: object, **kwargs: object) -> None:
        raise error

    # Only the command's own JSON parsing; PyJWT keeps the real json module.
    fake_json = types.SimpleNamespace(loads=raiser, dumps=json.dumps)
    monkeypatch.setattr(jwt_util, "json", fake_json)
    result = run("--verify", "--jwks", JWKS_URL, keys.sign(valid_claims()))
    assert result.stderr == JWKS_NOT_JSON
    assert_no_leak(result, SENTINEL)


def _key_loading_errors() -> list[BaseException]:
    from jwt import exceptions as e

    return [
        e.PyJWKError(SENTINEL),
        e.InvalidKeyError(SENTINEL),
        ValueError(SENTINEL),
        TypeError(SENTINEL),
    ]


@pytest.mark.parametrize("error", _key_loading_errors(), ids=lambda v: type(v).__name__)
def test_key_loading_errors_are_sanitised(
    monkeypatch: pytest.MonkeyPatch,
    keys: KeyPair,
    jwks: dict[str, Any],
    error: BaseException,
) -> None:
    def raiser(*args: object, **kwargs: object) -> None:
        raise error

    monkeypatch.setattr(jwt, "PyJWK", raiser)
    result = run("--verify", "--jwks", JWKS_URL, keys.sign(valid_claims()))
    assert result.stderr == JWKS_KEY_SET
    assert_no_leak(result, SENTINEL)


def test_header_decoding_errors_are_sanitised(
    monkeypatch: pytest.MonkeyPatch, keys: KeyPair, https: FakeNetwork
) -> None:
    def raiser(token: str) -> None:
        raise jwt.DecodeError(SENTINEL)

    monkeypatch.setattr(jwt, "get_unverified_header", raiser)
    result = run("--verify", "--jwks", JWKS_URL, keys.sign(valid_claims()))
    assert result.stderr == MALFORMED
    assert_no_leak(result, SENTINEL)
    assert https.connections == []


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


# ---- token header checks and key selection ---------------------------------


def verify(token: str, *extra: str) -> Result:
    return run("--verify", "--jwks", JWKS_URL, *extra, token)


@pytest.mark.parametrize(
    "header",
    [
        {"alg": "none", "kid": "k1"},
        {"alg": "HS256", "kid": "k1"},
        {"alg": "EdDSA", "kid": "k1"},
        {"alg": "rs256", "kid": "k1"},
        {"kid": "k1"},
        {"alg": 5, "kid": "k1"},
    ],
    ids=["none", "hs256", "eddsa", "lowercase", "missing", "non-string"],
)
def test_disallowed_algorithm_is_rejected_before_retrieval(
    jwks: dict[str, Any], https: FakeNetwork, header: dict[str, Any]
) -> None:
    token = raw_token(header, valid_claims())
    result = verify(token)
    assert result.stderr == ALGORITHM
    assert_expected_failure(result, token)
    assert https.connections == []


@pytest.mark.parametrize("kid", [None, ""], ids=["missing", "empty"])
def test_missing_kid_is_rejected_before_retrieval(
    jwks: dict[str, Any], https: FakeNetwork, kid: str | None
) -> None:
    header: dict[str, Any] = {"alg": "RS256"}
    if kid is not None:
        header["kid"] = kid
    result = verify(raw_token(header, valid_claims()))
    assert result.stderr == NO_KID
    assert_expected_failure(result)
    assert https.connections == []


@pytest.mark.parametrize(
    "kid", [5, ["k1"], {"k": 1}], ids=["integer", "list", "object"]
)
def test_non_string_kid_is_rejected_by_header_validation(
    jwks: dict[str, Any], https: FakeNetwork, kid: Any
) -> None:
    # PyJWT >= 2.15 rejects a non-string kid while parsing the header, in
    # verification and inspection alike, so no request is made (D7, D8).
    for args in (["--verify", "--jwks", JWKS_URL], []):
        alg = "RS256" if args else "none"
        result = run(*args, raw_token({"alg": alg, "kid": kid}, valid_claims()))
        assert result.stderr == "Error: Invalid token\n"
        assert_expected_failure(result)
    assert https.connections == []


def test_token_supplied_key_locations_are_ignored(
    keys: KeyPair, jwks: dict[str, Any], https: FakeNetwork
) -> None:
    token = keys.sign(
        valid_claims(),
        headers={
            "jku": "https://attacker.example.invalid/jwks",
            "x5u": "https://attacker.example.invalid/cert.pem",
        },
    )
    result = verify(token, "--aud", "a")
    assert result.exit_code == 0, result
    assert [c.host for c in https.connections] == ["jwks.example.invalid"]
    assert len(https.requests) == 1


def _with(jwk: dict[str, Any], drop: tuple[str, ...] = (), **members: Any) -> Any:
    updated = {k: v for k, v in jwk.items() if k not in drop}
    updated.update(members)
    return updated


def test_duplicate_signing_kid_is_ambiguous(
    keys: KeyPair, other_keys: KeyPair, jwks: dict[str, Any]
) -> None:
    jwks["keys"] = [keys.jwk, other_keys.jwk]
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.stderr == AMBIGUOUS
    assert_expected_failure(result)


def test_unrelated_duplicate_identifiers_do_not_block(
    keys: KeyPair, other_keys: KeyPair, jwks: dict[str, Any]
) -> None:
    jwks["keys"] = [
        _with(other_keys.jwk, drop=("alg", "key_ops"), use="enc"),
        keys.jwk,
        _with(other_keys.jwk, kid="dup"),
        _with(other_keys.jwk, kid="dup"),
        _with(other_keys.jwk, drop=("use",), kid="k1", key_ops=["encrypt"]),
    ]
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.exit_code == 0, result
    assert result.stderr == ""


@pytest.mark.parametrize(
    "members",
    [
        {"use": "enc"},
        {"key_ops": ["encrypt", "wrapKey"]},
        {"key_ops": []},
        {"use": "enc", "key_ops": ["encrypt"]},
        {"use": "SIG"},
    ],
    ids=["use-enc", "key-ops-encrypt", "key-ops-empty", "both-enc", "use-uppercase"],
)
def test_non_signing_key_is_not_used(
    keys: KeyPair, jwks: dict[str, Any], members: dict[str, Any]
) -> None:
    jwks["keys"] = [_with(keys.jwk, drop=("use", "key_ops"), **members)]
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.stderr == JWKS_NO_KEY
    assert_expected_failure(result)


@pytest.mark.parametrize(
    "members",
    [
        {"use": "sig"},
        {"key_ops": ["verify"]},
        {"use": "sig", "key_ops": ["verify"]},
        {"key_ops": ["sign", "verify"]},
        {"use": "sig", "key_ops": ["sign", "verify"]},
        {"use": "sig", "key_ops": ["verify", "sign"]},
        {},
    ],
    ids=[
        "use-sig",
        "key-ops-verify",
        "both",
        "sign-and-verify",
        "sig-with-sign-and-verify",
        "sig-with-verify-and-sign",
        "neither",
    ],
)
def test_valid_key_usage_metadata(
    keys: KeyPair, jwks: dict[str, Any], members: dict[str, Any]
) -> None:
    jwks["keys"] = [_with(keys.jwk, drop=("use", "key_ops"), **members)]
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.exit_code == 0, result


@pytest.mark.parametrize(
    "members",
    [
        {"use": 5},
        {"use": None},
        {"use": ["sig"]},
        {"key_ops": "verify"},
        {"key_ops": None},
        {"key_ops": ["verify", 5]},
        {"key_ops": ["verify", "verify"]},
        {"use": "sig", "key_ops": ["sign"]},
        {"use": "sig", "key_ops": []},
        {"use": "enc", "key_ops": ["verify"]},
    ],
    ids=[
        "use-integer",
        "use-null",
        "use-list",
        "key-ops-string",
        "key-ops-null",
        "key-ops-non-string",
        "key-ops-duplicate",
        "conflict-sig-without-verify",
        "conflict-sig-empty-ops",
        "conflict-enc-with-verify",
    ],
)
def test_malformed_or_conflicting_key_usage_is_rejected(
    keys: KeyPair, other_keys: KeyPair, jwks: dict[str, Any], members: dict[str, Any]
) -> None:
    # Fails closed even when another usable key carries the same kid.
    jwks["keys"] = [
        _with(other_keys.jwk, drop=("use", "key_ops"), **members),
        keys.jwk,
    ]
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.stderr == KEY_USAGE
    assert_expected_failure(result)


#: RFC 7517 section 4.3 operations unrelated to signatures, plus an
#: unregistered value, which cannot widen a verification key's purpose.
NON_SIGNATURE_OPS = (
    "encrypt",
    "decrypt",
    "wrapKey",
    "unwrapKey",
    "deriveKey",
    "deriveBits",
    "x-custom",
)


@pytest.mark.parametrize("use", ["sig", None], ids=["use-sig", "no-use"])
@pytest.mark.parametrize(
    "key_ops",
    [
        *(["verify", op] for op in NON_SIGNATURE_OPS),
        ["encrypt", "verify"],
        ["sign", "verify", "decrypt"],
        ["verify", "encrypt", "decrypt", "wrapKey", "unwrapKey"],
    ],
    ids=[
        *(f"verify-{op}" for op in NON_SIGNATURE_OPS),
        "encrypt-first",
        "sign-verify-decrypt",
        "all-encryption-ops",
    ],
)
def test_mixed_purpose_key_operations_are_rejected(
    keys: KeyPair, jwks: dict[str, Any], use: str | None, key_ops: list[str]
) -> None:
    members: dict[str, Any] = {"key_ops": key_ops}
    if use is not None:
        members["use"] = use
    jwks["keys"] = [_with(keys.jwk, drop=("use", "key_ops"), **members)]
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.stderr == KEY_USAGE
    assert_expected_failure(result)


def test_mixed_purpose_key_fails_closed_beside_a_valid_key(
    keys: KeyPair, other_keys: KeyPair, jwks: dict[str, Any]
) -> None:
    jwks["keys"] = [
        keys.jwk,
        _with(other_keys.jwk, use="sig", key_ops=["verify", "encrypt"]),
    ]
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.stderr == KEY_USAGE
    assert_expected_failure(result)


@pytest.mark.parametrize(
    "unrelated",
    [
        {"use": "sig", "key_ops": ["verify", "encrypt"]},
        {"key_ops": ["verify", "decrypt"]},
        {"key_ops": ["encrypt", "sign"]},
    ],
    ids=["sig-verify-encrypt", "verify-decrypt", "encrypt-sign"],
)
def test_mixed_purpose_unrelated_key_does_not_block(
    keys: KeyPair,
    other_keys: KeyPair,
    jwks: dict[str, Any],
    unrelated: dict[str, Any],
) -> None:
    jwks["keys"] = [
        _with(other_keys.jwk, drop=("use", "key_ops"), kid="other", **unrelated),
        keys.jwk,
    ]
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.exit_code == 0, result
    assert result.stderr == ""


@pytest.mark.parametrize(
    "key_ops",
    [["encrypt", "sign"], ["decrypt", "wrapKey"]],
    ids=["encrypt-sign", "decrypt-wrap"],
)
def test_key_without_verify_operation_is_ignored(
    keys: KeyPair, jwks: dict[str, Any], key_ops: list[str]
) -> None:
    jwks["keys"] = [_with(keys.jwk, drop=("use",), key_ops=key_ops)]
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.stderr == JWKS_NO_KEY
    assert_expected_failure(result)


@pytest.mark.parametrize("declared", ["RS256", "PS384", 5, None])
def test_declared_key_algorithm_must_match(
    keys: KeyPair, jwks: dict[str, Any], declared: Any
) -> None:
    jwks["keys"] = [_with(keys.jwk, alg=declared)]
    result = verify(keys.sign(valid_claims(), alg="PS256"), "--aud", "a")
    assert result.stderr == MISMATCH
    assert_expected_failure(result)


@pytest.mark.parametrize("alg", ["PS256", "PS384", "PS512", "RS384", "RS512"])
def test_rsa_key_without_alg_accepts_allowlisted_rsa_algorithms(
    keys: KeyPair, jwks: dict[str, Any], alg: str
) -> None:
    jwks["keys"] = [_with(keys.jwk, drop=("alg",))]
    result = verify(keys.sign(valid_claims(), alg=alg), "--aud", "a")
    assert result.exit_code == 0, result
    assert json.loads(result.stdout.split("\n\n")[0].split("\n", 1)[1])["alg"] == alg


def test_ec_key_verifies_es256(ec_keys: KeyPair, jwks: dict[str, Any]) -> None:
    jwks["keys"] = [ec_keys.jwk]
    result = verify(ec_keys.sign(valid_claims(), alg="ES256"), "--aud", "a")
    assert result.exit_code == 0, result
    assert result.stderr == ""


def test_key_type_must_fit_the_algorithm(
    keys: KeyPair, ec_keys: KeyPair, jwks: dict[str, Any]
) -> None:
    jwks["keys"] = [_with(keys.jwk, drop=("alg",))]
    result = verify(ec_keys.sign(valid_claims(), alg="ES256"), "--aud", "a")
    assert result.stderr == MISMATCH
    assert_expected_failure(result)


def test_ec_key_on_another_curve_is_rejected(
    ec_keys: KeyPair, jwks: dict[str, Any]
) -> None:
    other = ec.generate_private_key(ec.SECP384R1())
    jwks["keys"] = [
        _with(ECAlgorithm.to_jwk(other.public_key(), as_dict=True), kid="k1")
    ]
    result = verify(ec_keys.sign(valid_claims(), alg="ES256"), "--aud", "a")
    assert_expected_failure(result)


def test_short_rsa_key_is_rejected(short_keys: KeyPair, jwks: dict[str, Any]) -> None:
    jwks["keys"] = [short_keys.jwk]
    result = verify(short_keys.sign(valid_claims()), "--aud", "a")
    assert result.stderr == SHORT_KEY
    assert "InsecureKeyLengthWarning" not in result.stderr
    assert_expected_failure(result)


def test_malformed_unrelated_keys_do_not_block(
    keys: KeyPair, jwks: dict[str, Any]
) -> None:
    jwks["keys"] = [
        "junk",
        {"kty": "RSA", "n": "AA", "e": "AQAB", "kid": "other"},
        {"kid": "other", "use": 5},
        keys.jwk,
    ]
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.exit_code == 0, result


# ---- bounded HTTPS-only JWKS retrieval -----------------------------------------

TIMED_OUT = "Error: Could not retrieve the JWKS: the request timed out\n"
TLS_FAILED = (
    "Error: Could not retrieve the JWKS: the server's TLS certificate could not "
    "be verified\n"
)
REDIRECTED = (
    "Error: Could not retrieve the JWKS: the --jwks URL responded with a "
    "redirect, which is not followed; use the final HTTPS URL\n"
)
TOO_LARGE = "Error: Could not retrieve the JWKS: the response exceeds the 1 MiB limit\n"
MIB = 1024 * 1024
PROXY = "http://proxy.example.invalid:3128"


def jwks_body(keys: KeyPair, size: int | None = None) -> bytes:
    """A valid JWKS document, padded with an unused member to ``size`` bytes."""
    document: dict[str, Any] = {"keys": [keys.jwk], "pad": ""}
    body = json.dumps(document).encode()
    if size is not None:
        document["pad"] = "x" * (size - len(body))
        body = json.dumps(document).encode()
        assert len(body) == size
    return body


def test_successful_retrieval_is_one_bounded_request(
    keys: KeyPair, jwks: dict[str, Any], https: FakeNetwork
) -> None:
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.exit_code == 0, result
    (conn,) = https.connections
    assert len(https.requests) == 1
    assert conn.timeout == 5
    assert conn.response_closed
    assert conn.fake_socket.closed


def test_request_headers(
    keys: KeyPair, jwks: dict[str, Any], https: FakeNetwork
) -> None:
    verify(keys.sign(valid_claims()), "--aud", "a")
    head = https.requests[0].lower().splitlines()
    assert head[0] == "get /keys http/1.1"
    assert "host: jwks.example.invalid" in head
    assert "accept: application/json" in head
    assert not [h for h in head if h.startswith(("authorization", "cookie"))]
    # Only http.client's default "identity": compression is never requested.
    assert [h for h in head if h.startswith("accept-encoding")] in (
        [],
        ["accept-encoding: identity"],
    )


def test_tls_is_verified_against_the_jwks_host(
    keys: KeyPair, jwks: dict[str, Any], https: FakeNetwork
) -> None:
    verify(keys.sign(valid_claims()), "--aud", "a")
    (conn,) = https.connections
    assert (conn.host, conn.port, conn.tunnel_host) == (
        "jwks.example.invalid",
        443,
        None,
    )
    assert conn.server_hostname == "jwks.example.invalid"
    assert conn.tls_context.verify_mode == ssl.CERT_REQUIRED
    assert conn.tls_context.check_hostname is True


def test_global_opener_is_not_changed(
    keys: KeyPair, jwks: dict[str, Any], https: FakeNetwork
) -> None:
    before = getattr(urllib.request, "_opener", None)
    assert verify(keys.sign(valid_claims()), "--aud", "a").exit_code == 0
    assert getattr(urllib.request, "_opener", None) is before


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        (Reply(connect_error=ConnectionRefusedError(SENTINEL)), JWKS_UNREACHABLE),
        (Reply(connect_error=TimeoutError(SENTINEL)), TIMED_OUT),
        (Reply(read_error=TimeoutError(SENTINEL)), TIMED_OUT),
        (
            Reply(
                http_response(b'{"keys": [', content_length=10**5),
                read_error=TimeoutError(SENTINEL),
            ),
            TIMED_OUT,
        ),
        (Reply(connect_error=ssl.SSLCertVerificationError(SENTINEL)), TLS_FAILED),
        (Reply(connect_error=ssl.SSLError(SENTINEL)), JWKS_UNREACHABLE),
        (Reply(b"garbage " + SENTINEL.encode() + b"\r\n\r\n"), JWKS_UNREACHABLE),
        (Reply(b""), JWKS_UNREACHABLE),
    ],
    ids=[
        "refused",
        "connect-timeout",
        "header-read-timeout",
        "body-read-timeout",
        "tls-verification",
        "other-tls-error",
        "not-http",
        "closed-without-response",
    ],
)
def test_connection_failures(
    keys: KeyPair, https: FakeNetwork, reply: Reply, expected: str
) -> None:
    https.serve(reply)
    result = verify(keys.sign(valid_claims()))
    assert result.stderr == expected
    assert_no_leak(result, SENTINEL)
    assert len(https.connections) == 1


@pytest.mark.parametrize("status", [401, 404, 500, 203, 204])
def test_non_200_status(keys: KeyPair, https: FakeNetwork, status: int) -> None:
    https.serve_body(json.dumps({"keys": [], "x": SENTINEL}).encode(), status=status)
    result = verify(keys.sign(valid_claims()))
    assert result.stderr == JWKS_UNREACHABLE
    assert_no_leak(result, SENTINEL)
    assert https.connections[0].response_closed


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
@pytest.mark.parametrize(
    "location",
    [
        f"https://{SENTINEL}.invalid/keys",
        f"http://jwks.example.invalid/keys?{SENTINEL}",
    ],
    ids=["other-host", "http"],
)
def test_redirects_are_not_followed(
    keys: KeyPair, https: FakeNetwork, status: int, location: str
) -> None:
    https.serve_body(
        b"moved", status=status, reason="Moved", headers={"Location": location}
    )
    result = verify(keys.sign(valid_claims()))
    assert result.stderr == REDIRECTED
    assert_no_leak(result, SENTINEL, location)
    assert [c.host for c in https.connections] == ["jwks.example.invalid"]
    assert https.connections[0].response_closed


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"\xff\xfe{}",
        b'\xef\xbb\xbf{"keys": []}',
        b"<html>" + SENTINEL.encode() + b"</html>",
        b"[" * 100000,
        b"1" * 5000,
    ],
    ids=["empty", "invalid-utf8", "utf8-bom", "not-json", "deep-nesting", "huge-int"],
)
def test_invalid_bodies(keys: KeyPair, https: FakeNetwork, body: bytes) -> None:
    https.serve_body(body)
    result = verify(keys.sign(valid_claims()))
    assert result.stderr == JWKS_NOT_JSON
    assert_no_leak(result, SENTINEL)
    assert https.connections[0].response_closed


@pytest.mark.parametrize(
    "framing",
    [{}, {"content_length": None}, {"chunked": True}],
    ids=["content-length", "close-delimited", "chunked"],
)
def test_body_of_exactly_one_mib_is_accepted(
    keys: KeyPair, https: FakeNetwork, framing: dict[str, Any]
) -> None:
    https.serve_body(jwks_body(keys, MIB), **framing)
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.exit_code == 0, result


@pytest.mark.parametrize(
    "framing",
    [{}, {"content_length": None}, {"chunked": True}],
    ids=["content-length", "close-delimited", "chunked"],
)
def test_body_over_one_mib_is_rejected(
    keys: KeyPair, https: FakeNetwork, framing: dict[str, Any]
) -> None:
    https.serve_body(jwks_body(keys, MIB + 1), **framing)
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.stderr == TOO_LARGE
    assert_no_leak(result)
    assert https.connections[0].response_closed


def test_oversized_stream_stops_reading_near_the_limit(
    keys: KeyPair, https: FakeNetwork
) -> None:
    https.serve_body(b"[" + b" " * (8 * MIB) + b"]", content_length=None)
    result = verify(keys.sign(valid_claims()))
    assert result.stderr == TOO_LARGE
    # At most the limit plus one read, plus buffering and the header block.
    assert https.connections[0].bytes_received < MIB + 2 * 65536


def test_declared_oversize_is_rejected_before_reading(
    keys: KeyPair, https: FakeNetwork
) -> None:
    https.serve_body(jwks_body(keys), content_length=MIB + 1)
    result = verify(keys.sign(valid_claims()))
    assert result.stderr == TOO_LARGE
    assert https.connections[0].response_closed


def test_understated_content_length_ignores_the_extra(
    keys: KeyPair, https: FakeNetwork
) -> None:
    body = jwks_body(keys)
    https.serve_body(body + b"x" * (2 * MIB), content_length=len(body))
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.exit_code == 0, result


def test_overstated_content_length_is_a_connection_error(
    keys: KeyPair, https: FakeNetwork
) -> None:
    body = jwks_body(keys)
    https.serve_body(body, content_length=len(body) + 100)
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.stderr == JWKS_UNREACHABLE
    assert https.connections[0].response_closed


class SteppingClock:
    """A ``time.monotonic`` stand-in that advances on every call."""

    def __init__(self, *, step: float = 0.0, after_first: float = 0.0) -> None:
        self.now = 0.0
        self.step = step
        self.after_first = after_first
        self.calls = 0

    def monotonic(self) -> float:
        value = self.now
        self.now += self.step + (self.after_first if self.calls == 0 else 0.0)
        self.calls += 1
        return value


def test_deadline_stops_a_slow_body(
    monkeypatch: pytest.MonkeyPatch, keys: KeyPair, https: FakeNetwork
) -> None:
    clock = SteppingClock(step=4.0)
    monkeypatch.setattr(jwt_util, "time", clock)
    https.serve_body(jwks_body(keys, 600 * 1024), content_length=None)
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.stderr == TIMED_OUT
    assert https.connections[0].response_closed
    assert https.connections[0].bytes_received < 600 * 1024


def test_deadline_already_passed_when_headers_arrive(
    monkeypatch: pytest.MonkeyPatch, keys: KeyPair, https: FakeNetwork
) -> None:
    monkeypatch.setattr(jwt_util, "time", SteppingClock(after_first=16.0))
    https.serve_body(jwks_body(keys))
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.stderr == TIMED_OUT
    assert https.connections[0].response_closed


def test_fast_body_within_deadline(
    monkeypatch: pytest.MonkeyPatch, keys: KeyPair, https: FakeNetwork
) -> None:
    monkeypatch.setattr(jwt_util, "time", SteppingClock(step=1.0))
    https.serve_body(jwks_body(keys, 300 * 1024), content_length=None)
    assert verify(keys.sign(valid_claims()), "--aud", "a").exit_code == 0


def test_limits_are_the_approved_constants() -> None:
    assert jwt_util.JWKS_TIMEOUT_SECONDS == 5
    assert jwt_util.JWKS_DEADLINE_SECONDS == 15
    assert jwt_util.JWKS_MAX_BYTES == MIB


# ---- proxies (D11) -------------------------------------------------------------


def test_https_proxy_is_used_through_a_verified_tunnel(
    monkeypatch: pytest.MonkeyPatch,
    keys: KeyPair,
    jwks: dict[str, Any],
    https: FakeNetwork,
) -> None:
    monkeypatch.setenv("HTTPS_PROXY", PROXY)
    result = verify(keys.sign(valid_claims()), "--aud", "a")
    assert result.exit_code == 0, result
    (conn,) = https.connections
    assert (conn.host, conn.port) == ("proxy.example.invalid", 3128)
    assert conn.tunnel_host == "jwks.example.invalid"
    assert bytes(conn.fake_socket.sent).startswith(
        b"CONNECT jwks.example.invalid:443 HTTP/1.1\r\n"
    )
    assert conn.server_hostname == "jwks.example.invalid"
    assert conn.tls_context.verify_mode == ssl.CERT_REQUIRED
    assert conn.tls_context.check_hostname is True
    assert len(https.requests) == 1
    assert https.requests[0].startswith("GET /keys HTTP/1.1")


def test_lowercase_https_proxy_is_used(
    monkeypatch: pytest.MonkeyPatch,
    keys: KeyPair,
    jwks: dict[str, Any],
    https: FakeNetwork,
) -> None:
    monkeypatch.setenv("https_proxy", PROXY)
    assert verify(keys.sign(valid_claims()), "--aud", "a").exit_code == 0
    assert https.connections[0].host == "proxy.example.invalid"


@pytest.mark.parametrize("no_proxy", ["jwks.example.invalid", ".example.invalid", "*"])
def test_no_proxy_connects_directly(
    monkeypatch: pytest.MonkeyPatch,
    keys: KeyPair,
    jwks: dict[str, Any],
    https: FakeNetwork,
    no_proxy: str,
) -> None:
    monkeypatch.setenv("HTTPS_PROXY", PROXY)
    monkeypatch.setenv("NO_PROXY", no_proxy)
    assert verify(keys.sign(valid_claims()), "--aud", "a").exit_code == 0
    (conn,) = https.connections
    assert (conn.host, conn.tunnel_host) == ("jwks.example.invalid", None)
    assert conn.tls_context.verify_mode == ssl.CERT_REQUIRED


def test_proxy_does_not_follow_redirects(
    monkeypatch: pytest.MonkeyPatch, keys: KeyPair, https: FakeNetwork
) -> None:
    monkeypatch.setenv("HTTPS_PROXY", PROXY)
    https.serve_body(
        b"", status=302, reason="Found", headers={"Location": "http://x.invalid/"}
    )
    result = verify(keys.sign(valid_claims()))
    assert result.stderr == REDIRECTED
    assert len(https.connections) == 1


def test_proxy_refusing_the_tunnel(
    monkeypatch: pytest.MonkeyPatch, keys: KeyPair, https: FakeNetwork
) -> None:
    monkeypatch.setenv("HTTPS_PROXY", PROXY)
    https.serve(
        Reply(
            tunnel=(
                f"HTTP/1.1 407 Proxy Authentication Required\r\nX-Reason: {SENTINEL}"
                "\r\n\r\n"
            ).encode()
        )
    )
    result = verify(keys.sign(valid_claims()))
    assert result.stderr == JWKS_UNREACHABLE
    assert_no_leak(result, SENTINEL, "407")
    assert https.requests == []


def test_proxy_tls_failure_is_reported(
    monkeypatch: pytest.MonkeyPatch, keys: KeyPair, https: FakeNetwork
) -> None:
    monkeypatch.setenv("HTTPS_PROXY", PROXY)
    https.serve(Reply(connect_error=ssl.SSLCertVerificationError(SENTINEL)))
    result = verify(keys.sign(valid_claims()))
    assert result.stderr == TLS_FAILED


# ---- registered claims during verification -----------------------------------


@pytest.mark.parametrize(
    ("claims", "extra", "expected"),
    [
        (
            valid_claims(iat=int(time.time()) + 3600),
            ["--aud", "a"],
            "The token is not yet valid (nbf or iat is in the future)",
        ),
        (
            {k: v for k, v in valid_claims().items() if k != "iss"},
            ["--aud", "a", "--iss", ISSUER],
            "The token is missing the required 'iss' claim",
        ),
        (
            valid_claims(iss=5),
            ["--aud", "a", "--iss", ISSUER],
            "Invalid issuer: the token's issuer does not match --iss",
        ),
        (valid_claims(sub=5), ["--aud", "a"], "Invalid token"),
        (valid_claims(jti=["x"]), ["--aud", "a"], "Invalid token"),
        (valid_claims(exp=[1]), ["--aud", "a"], MALFORMED[len("Error: ") : -1]),
    ],
    ids=[
        "iat-future",
        "missing-iss",
        "non-string-iss",
        "non-string-sub",
        "non-string-jti",
        "exp-list",
    ],
)
def test_claim_failures_have_fixed_messages(
    keys: KeyPair,
    jwks: dict[str, Any],
    claims: dict[str, Any],
    extra: list[str],
    expected: str,
) -> None:
    claims = {**claims, "name": SENTINEL}
    token = keys.sign(claims)
    result = verify(token, *extra)
    assert result.stderr == f"Error: {expected}\n"
    assert_expected_failure(result, SENTINEL, token)


def test_optional_claims_stay_optional(keys: KeyPair, jwks: dict[str, Any]) -> None:
    result = verify(keys.sign({}))
    assert result.exit_code == 0, result
    assert result.stderr == ""


def test_failed_verification_never_falls_back_to_inspection(
    keys: KeyPair, jwks: dict[str, Any]
) -> None:
    token = keys.sign(valid_claims(exp=int(time.time()) - 600, name=SENTINEL))
    result = verify(token, "--aud", "a")
    assert result.stderr == "Error: Signature has expired\n"
    assert_expected_failure(result, SENTINEL, "user-1")


def test_unknown_critical_header_cannot_be_inspected() -> None:
    token = unsigned({"sub": SENTINEL}, headers={"crit": ["x-unknown"], "x-unknown": 1})
    result = run(token)
    assert result.stderr == "Error: Invalid token\n"
    assert_expected_failure(result, SENTINEL)


# ---- confidentiality across every failure category (design section 10) ---------

Q = "q-s3cret-41b7"  # a URL query value, e.g. an access token
LOC = "loc-s3cret-9d2e"  # a redirect target
BODY = "body-s3cret-c03f"  # response content
CLAIM = "claim-s3cret-5a61"  # a decoded claim value
AUD = "aud-s3cret-77e0"
ISS = "https://iss-s3cret-2b9c.invalid"
SECRET_URL = f"{JWKS_URL}?access_token={Q}"


def _chain(error: BaseException) -> BaseException:
    """Give ``error`` a cause whose message is a sentinel, as libraries do."""
    error.__cause__ = RuntimeError(f"underlying {SENTINEL}")
    return error


def _confidentiality_cases(keys: KeyPair, short_keys: KeyPair) -> list[Any]:
    body = f"<html>{BODY}</html>".encode()
    signing = keys.jwk
    return [
        (
            "connection",
            Reply(connect_error=_chain(ConnectionRefusedError(SENTINEL))),
            None,
        ),
        ("timeout", Reply(connect_error=_chain(TimeoutError(SENTINEL))), None),
        (
            "tls",
            Reply(connect_error=_chain(ssl.SSLCertVerificationError(SENTINEL))),
            None,
        ),
        ("read", Reply(read_error=_chain(ConnectionResetError(SENTINEL))), None),
        ("http-status", Reply(http_response(body, status=500)), None),
        (
            "redirect",
            Reply(
                http_response(
                    body,
                    status=302,
                    headers={"Location": f"https://{LOC}.invalid/?{Q}"},
                )
            ),
            None,
        ),
        (
            "oversized",
            Reply(http_response(body + b" " * MIB, content_length=None)),
            None,
        ),
        ("not-json", Reply(http_response(body)), None),
        ("key-set", None, {"keys": BODY}),
        ("no-key", None, {"keys": [_with(signing, kid=BODY)]}),
        ("ambiguous", None, {"keys": [signing, _with(signing, x=BODY)]}),
        ("mismatch", None, {"keys": [_with(signing, alg="ES256", x=BODY)]}),
        ("key-usage", None, {"keys": [_with(signing, use=[BODY])]}),
        (
            "unloadable-key",
            None,
            {"keys": [{"kid": "k1", "kty": "RSA", "n": BODY, "e": BODY}]},
        ),
        ("short-key", None, {"keys": [_with(short_keys.jwk, x=BODY)]}),
    ]


@pytest.mark.parametrize(
    "case",
    [
        "connection",
        "timeout",
        "tls",
        "read",
        "http-status",
        "redirect",
        "oversized",
        "not-json",
        "key-set",
        "no-key",
        "ambiguous",
        "mismatch",
        "key-usage",
        "unloadable-key",
        "short-key",
    ],
)
def test_retrieval_and_selection_failures_disclose_nothing(
    keys: KeyPair, short_keys: KeyPair, https: FakeNetwork, case: str
) -> None:
    (reply, document) = {
        name: (reply, document)
        for name, reply, document in _confidentiality_cases(keys, short_keys)
    }[case]
    if reply is not None:
        https.serve(reply)
    else:
        https.serve_json(document)
    signer = short_keys if case == "short-key" else keys
    token = signer.sign(valid_claims(sub=CLAIM, aud=AUD, iss=ISS))
    result = run("--verify", "--jwks", SECRET_URL, "--aud", AUD, "--iss", ISS, token)
    assert result.stdout == ""
    assert_expected_failure(result)
    secrets = (SENTINEL, SECRET_URL, Q, LOC, BODY, CLAIM, AUD, ISS, keys.jwk["n"])
    assert_no_leak(result, *secrets, token, *token.split("."))


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (_chain(jwt.InvalidKeyError(SENTINEL)), JWKS_KEY_SET),
        (_chain(ValueError(SENTINEL)), JWKS_KEY_SET),
        (_chain(TypeError(SENTINEL)), JWKS_KEY_SET),
    ],
    ids=lambda v: type(v).__name__ if isinstance(v, BaseException) else "",
)
def test_chained_key_loading_errors_disclose_nothing(
    monkeypatch: pytest.MonkeyPatch,
    keys: KeyPair,
    jwks: dict[str, Any],
    error: BaseException,
    expected: str,
) -> None:
    def raiser(*args: object, **kwargs: object) -> None:
        raise error

    monkeypatch.setattr(jwt, "PyJWK", raiser)
    result = run("--verify", "--jwks", SECRET_URL, keys.sign(valid_claims()))
    assert result.stderr == expected
    assert_no_leak(result, SENTINEL, Q)


@pytest.mark.parametrize(
    "error",
    [
        _chain(json.JSONDecodeError(SENTINEL, SENTINEL, 0)),
        _chain(RecursionError(SENTINEL)),
    ],
    ids=lambda v: type(v).__name__,
)
def test_chained_parsing_errors_disclose_nothing(
    monkeypatch: pytest.MonkeyPatch,
    keys: KeyPair,
    jwks: dict[str, Any],
    error: BaseException,
) -> None:
    def raiser(*args: object, **kwargs: object) -> None:
        raise error

    monkeypatch.setattr(jwt_util, "json", types.SimpleNamespace(loads=raiser))
    result = run("--verify", "--jwks", SECRET_URL, keys.sign(valid_claims()))
    assert result.stderr == JWKS_NOT_JSON
    assert_no_leak(result, SENTINEL, Q)


@pytest.mark.parametrize(
    ("claims", "extra"),
    [
        (valid_claims(sub=CLAIM, exp=int(time.time()) - 600), ["--aud", "a"]),
        (valid_claims(sub=CLAIM, aud=CLAIM), ["--aud", AUD]),
        (valid_claims(sub=CLAIM, iss=CLAIM), ["--aud", "a", "--iss", ISS]),
        (valid_claims(sub=CLAIM, nbf=int(time.time()) + 600), ["--aud", "a"]),
    ],
    ids=["expired", "wrong-aud", "wrong-iss", "not-yet-valid"],
)
def test_claim_failures_disclose_no_claims_or_option_values(
    keys: KeyPair, jwks: dict[str, Any], claims: dict[str, Any], extra: list[str]
) -> None:
    token = keys.sign(claims)
    result = run("--verify", "--jwks", SECRET_URL, *extra, token)
    assert_expected_failure(result)
    assert_no_leak(result, CLAIM, AUD, ISS, Q, token, *token.split("."))


def test_rejected_headers_disclose_nothing(https: FakeNetwork) -> None:
    for header in ({"alg": "HS256", "kid": CLAIM}, {"alg": "RS256", "x": CLAIM}):
        token = raw_token(header, valid_claims(sub=CLAIM))
        result = run("--verify", "--jwks", SECRET_URL, "--aud", AUD, token)
        assert_expected_failure(result)
        assert_no_leak(result, CLAIM, AUD, Q, token)
    assert https.connections == []


def test_debug_mode_shows_the_underlying_transport_error(
    keys: KeyPair, https: FakeNetwork
) -> None:
    https.serve(Reply(connect_error=ConnectionRefusedError("refused")))
    result = run(
        "--verify",
        "--jwks",
        JWKS_URL,
        keys.sign(valid_claims()),
        env={"JWT_DECODE_DEBUG": "1"},
    )
    assert result.exit_code == 1
    assert "Traceback" in result.stderr
    assert "ConnectionRefusedError" in result.stderr
    assert result.stderr.endswith(JWKS_UNREACHABLE)


def test_debug_mode_shows_the_underlying_selection_error(
    keys: KeyPair, jwks: dict[str, Any]
) -> None:
    jwks["keys"] = [{"kid": "k1", "kty": "RSA", "n": "AA", "e": "AQAB"}]
    result = run(
        "--verify",
        "--jwks",
        JWKS_URL,
        keys.sign(valid_claims()),
        env={"JWT_DECODE_DEBUG": "1"},
    )
    assert "Traceback" in result.stderr
    assert "jwt.exceptions.InvalidKeyError" in result.stderr
    assert result.stderr.endswith(JWKS_KEY_SET)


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
