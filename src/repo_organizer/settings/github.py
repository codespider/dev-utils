"""The only module that talks to GitHub, through the GitHub CLI (``gh api``).

``gh`` owns authentication: this module never reads, stores or prints a token.
Every command is an argument list (never a shell) and request bodies travel on
stdin. GitHub.com only.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import UTC, datetime
from typing import Any

from git_common.git import redact as redact_urls

TIMEOUT = 60.0
API_VERSION = "2022-11-28"

_OWNER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
_REPO = re.compile(r"[A-Za-z0-9._-]{1,100}")
_PATH = re.compile(r"[A-Za-z0-9][A-Za-z0-9/_.,=&?~-]*")
_TOKEN = re.compile(r"gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}")
_AUTH_HEADER = re.compile(r"(?i)(authorization:\s*)(?:(?:bearer|token|basic)\s+)?\S+")
_HTTP_CODE = re.compile(r"\(HTTP (\d{3})\)")

FATAL_KINDS = frozenset({"gh-missing", "not-authenticated", "rate-limited"})


def redact(text: str) -> str:
    """Mask tokens, authorization headers and URL credentials."""
    text = _AUTH_HEADER.sub(r"\1***", text)
    return redact_urls(_TOKEN.sub("***", text))


class GitHubError(Exception):
    """A classified GitHub or ``gh`` failure (message is already redacted)."""

    def __init__(self, kind: str, message: str, status: int | None = None) -> None:
        self.kind = kind
        self.status = status
        super().__init__(redact(message))

    @property
    def fatal(self) -> bool:
        """True when no further request can succeed (stop the whole run)."""
        return self.kind in FATAL_KINDS


def valid_owner(name: str) -> bool:
    return _OWNER.fullmatch(name) is not None


def valid_repo(name: str) -> bool:
    return _REPO.fullmatch(name) is not None and name not in {".", ".."}


def parse_full_name(text: str) -> tuple[str, str]:
    """Split ``OWNER/REPO``; raise ``ValueError`` if it is not a valid name."""
    owner, sep, repo = text.partition("/")
    if not sep or not valid_owner(owner) or not valid_repo(repo):
        raise ValueError(f"{text!r} is not a valid OWNER/REPO name")
    return owner, repo


def _reset_hint(headers: dict[str, str]) -> str:
    raw = headers.get("x-ratelimit-reset", "")
    if raw.isdigit():
        when = datetime.fromtimestamp(int(raw), UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
        return f" The limit resets at {when}."
    after = headers.get("retry-after", "")
    return f" Retry after {after} seconds." if after.isdigit() else ""


def classify(status: int, headers: dict[str, str], message: str) -> GitHubError:
    """Map an HTTP failure to a :class:`GitHubError` without over-claiming."""
    detail = redact(message) or f"HTTP {status}"
    low = detail.lower()
    if status == 401:
        return GitHubError(
            "not-authenticated",
            f"GitHub rejected the credentials ({detail}). Run `gh auth login`.",
            status,
        )
    if status in (403, 429):
        if (
            status == 429
            or headers.get("x-ratelimit-remaining") == "0"
            or "retry-after" in headers
            or "rate limit" in low
        ):
            return GitHubError(
                "rate-limited",
                f"GitHub rate limit reached ({detail}).{_reset_hint(headers)}",
                status,
            )
        hint = ""
        if "x-github-sso" in headers:
            hint = " The token may need SSO authorisation for this organisation."
        return GitHubError(
            "permission",
            f"Permission denied ({detail}). The cause is not certain: the "
            f"account may lack the required access.{hint}",
            status,
        )
    if status == 404:
        return GitHubError(
            "not-found",
            "Not found: the repository does not exist or this account cannot see "
            f"it ({detail}).",
            status,
        )
    if status == 422:
        return GitHubError(
            "validation", f"GitHub rejected the request: {detail}", status
        )
    if status >= 500:
        return GitHubError(
            "transient", f"GitHub server error (HTTP {status}): {detail}", status
        )
    return GitHubError(
        "unexpected", f"Unexpected response (HTTP {status}): {detail}", status
    )


def _failure(stderr: str) -> GitHubError:
    """Classify a ``gh`` failure that carries no HTTP response."""
    text = redact(stderr.strip()) or "(no error output)"
    if "gh auth login" in text:
        return GitHubError(
            "not-authenticated", "GitHub CLI is not logged in. Run `gh auth login`."
        )
    return GitHubError("transient", f"gh api failed: {text}")


def _split_response(stdout: str) -> tuple[int, dict[str, str], str]:
    """Split ``gh api -i`` output into status, lower-cased headers and body."""
    text = stdout.replace("\r\n", "\n")
    head, _, body = text.partition("\n\n")
    lines = head.split("\n")
    parts = lines[0].split()
    if len(parts) < 2 or not parts[0].startswith("HTTP/") or not parts[1].isdigit():
        raise ValueError("no HTTP status line")
    headers = {}
    for line in lines[1:]:
        key, _, value = line.partition(":")
        headers[key.strip().lower()] = value.strip()
    return int(parts[1]), headers, body


def _message(body: str) -> str:
    try:
        data = json.loads(body)
    except ValueError:
        return body.strip()[:200]
    if isinstance(data, dict) and isinstance(data.get("message"), str):
        return str(data["message"])
    return ""


def request(
    method: str,
    path: str,
    *,
    body: dict[str, Any] | None = None,
    paginate: bool = False,
) -> Any:
    """Call the GitHub REST API and return the parsed JSON (a list if paginated).

    ``path`` is relative (``repos/OWNER/REPO``) and built from validated names.
    Raises :class:`GitHubError` for every failure.
    """
    if _PATH.fullmatch(path) is None:
        raise ValueError(f"unsafe API path: {path!r}")
    argv = [
        "gh",
        "api",
        "--hostname",
        "github.com",
        "-H",
        f"X-GitHub-Api-Version: {API_VERSION}",
        "--method",
        method,
    ]
    # Paginated calls cannot combine --slurp with -i, so their status comes from
    # stderr; single calls use -i to see status and rate-limit headers.
    argv += ["--paginate", "--slurp"] if paginate else ["-i"]
    if body is not None:
        argv += ["--input", "-"]
    argv.append(path)
    env = dict(os.environ)
    env["GH_PROMPT_DISABLED"] = "1"
    try:
        proc = subprocess.run(
            argv,
            input=json.dumps(body) if body is not None else "",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT,
            env=env,
            check=False,
        )
    except FileNotFoundError as exc:
        raise GitHubError(
            "gh-missing",
            "GitHub CLI (`gh`) was not found. Install it from https://cli.github.com "
            "and run `gh auth login`.",
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise GitHubError(
            "transient", f"gh api timed out after {TIMEOUT:g} seconds."
        ) from exc
    if paginate:
        return _paginated(proc)
    try:
        status, headers, text = _split_response(proc.stdout)
    except ValueError:
        if proc.returncode != 0:
            raise _failure(proc.stderr) from None
        raise GitHubError("malformed", "Unreadable response from `gh api`.") from None
    if status >= 400 or proc.returncode != 0:
        raise classify(status, headers, _message(text))
    if not text.strip():
        return None
    try:
        return json.loads(text)
    except ValueError:
        raise GitHubError(
            "malformed", "GitHub returned a response that is not JSON."
        ) from None


def _paginated(proc: subprocess.CompletedProcess[str]) -> list[Any]:
    if proc.returncode != 0:
        match = _HTTP_CODE.search(proc.stderr)
        if match is None:
            raise _failure(proc.stderr)
        message = proc.stderr.strip().splitlines()[0] if proc.stderr.strip() else ""
        raise classify(int(match.group(1)), {}, message.removeprefix("gh: "))
    try:
        pages = json.loads(proc.stdout)
    except ValueError:
        raise GitHubError(
            "malformed", "GitHub returned a response that is not JSON."
        ) from None
    if not isinstance(pages, list) or not all(isinstance(p, list) for p in pages):
        raise GitHubError("malformed", "GitHub returned an unexpected list shape.")
    return [item for page in pages for item in page]
