"""Parse and validate Git remote URLs for ``repo clone``.

Accepted: ``https://``, ``ssh://`` and scp-like ``[user@]host:path``. Everything
is checked before any filesystem change or Git process. Error messages never
include URL user information.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from git_common.git import redact

from .errors import UsageProblem

MAX_NAMESPACE_SEGMENTS = 3
"""``<host>/<up to 3 namespace segments>/<name>`` keeps clones within MAX_DEPTH."""

# No "scheme://...@" in this text: the CLI's credential redaction would mask it.
SUPPORTED = (
    "https://host/namespace/name[.git], ssh://host[:port]/namespace/name[.git] "
    "or [user@]host:namespace/name[.git]"
)

_HOST = re.compile(
    r"^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$"
)
_SCP = re.compile(r"^(?:(?P<user>[^@/:\s]+)@)?(?P<host>[^@/:\s]+):(?P<path>.+)$")
_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.\-]*)://")


class InvalidURL(UsageProblem):
    pass


@dataclass(frozen=True)
class CloneSource:
    url: str
    host: str
    namespace: tuple[str, ...]
    name: str

    @property
    def display(self) -> str:
        return redact(self.url)


def _fail(url: str, reason: str) -> InvalidURL:
    shown = redact(url) if "://" in url else url
    return InvalidURL(f"Cannot clone {shown!r}: {reason}.")


def _has_control(text: str) -> bool:
    return any(ord(c) < 32 or ord(c) == 127 for c in text)


def _check_segment(url: str, segment: str) -> None:
    if not segment:
        raise _fail(url, "the path contains an empty segment")
    if segment in (".", ".."):
        raise _fail(url, f"path segment {segment!r} is not allowed")
    if segment.startswith(("-", "~")):
        raise _fail(url, f"path segment {segment!r} must not start with '-' or '~'")
    if "%" in segment or "\\" in segment or _has_control(segment):
        raise _fail(
            url,
            f"path segment {segment!r} contains '%', a backslash or a control "
            "character",
        )


def parse(url: str) -> CloneSource:
    if url.startswith("-"):
        raise InvalidURL("The repository URL must not start with '-'.")
    if not url or _has_control(url) or url != url.strip():
        raise _fail(url, "it contains whitespace at the ends or control characters")
    scheme_match = _SCHEME.match(url)
    if scheme_match:
        scheme = scheme_match.group(1).lower()
        if scheme not in ("https", "ssh"):
            raise _fail(url, f"the '{scheme}' scheme is not supported; use {SUPPORTED}")
        if "?" in url or "#" in url:
            raise _fail(url, "query strings and fragments are not supported")
        parts = urlsplit(url)
        if parts.password is not None:
            raise _fail(
                url,
                "URLs with embedded passwords are not accepted; configure a Git "
                "credential helper (git help credentials) or use SSH instead",
            )
        if "[" in parts.netloc:
            raise _fail(url, "IPv6 host literals are not supported")
        try:
            parts.port  # noqa: B018 - validates the port
        except ValueError:
            raise _fail(url, "the port is not a number") from None
        host = (parts.hostname or "").lower()
        path = parts.path
    elif "::" in url:
        raise _fail(url, f"Git transport syntax is not supported; use {SUPPORTED}")
    else:
        m = _SCP.match(url)
        if not m:
            raise _fail(url, f"it is not a recognised Git URL; use {SUPPORTED}")
        host = m.group("host").lower()
        path = m.group("path")
    if not _HOST.match(host):
        raise _fail(url, f"{host!r} is not a valid host name")
    path = path.strip("/")
    if not path:
        raise _fail(url, "it has no repository path")
    segments = path.split("/")
    for segment in segments:
        _check_segment(url, segment)
    name = segments[-1]
    if name.endswith(".git"):
        name = name[: -len(".git")]
    _check_segment(url, name)
    namespace = tuple(segments[:-1])
    if len(namespace) > MAX_NAMESPACE_SEGMENTS:
        raise _fail(
            url,
            f"namespaces deeper than {MAX_NAMESPACE_SEGMENTS} segments are not "
            "supported",
        )
    return CloneSource(url, host, namespace, name)
