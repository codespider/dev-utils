"""Helpers for the ``repo settings`` tests: a scripted GitHub boundary.

``Script`` replaces ``github.request``: each expected request is queued with
its response (or error); an unexpected or out-of-order request fails the test.
There is deliberately no GitHub simulator.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from repo_organizer.settings import github
from repo_organizer.settings.config import SETTINGS


@dataclass
class Expected:
    method: str
    path: str
    response: Any
    body: Any
    error: Exception | None


class Script:
    def __init__(self) -> None:
        self.queue: list[Expected] = []
        self.calls: list[tuple[str, str, Any]] = []

    def expect(
        self,
        method: str,
        path: str,
        response: Any = None,
        *,
        body: Any = None,
        error: Exception | None = None,
    ) -> Script:
        self.queue.append(Expected(method, path, response, body, error))
        return self

    def get(self, name: str, **kw: Any) -> Script:
        """Queue ``GET repos/<name>`` answered by :func:`repo_body`."""
        return self.expect("GET", f"repos/{name}", repo_body(name, **kw))

    def __call__(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        paginate: bool = False,
    ) -> Any:
        call = (method, path, body)
        self.calls.append(call)
        assert self.queue, f"unexpected request {call}"
        nxt = self.queue.pop(0)
        assert (nxt.method, nxt.path, nxt.body) == call, f"expected {nxt}, got {call}"
        if nxt.error is not None:
            raise nxt.error
        return nxt.response

    @property
    def writes(self) -> list[tuple[str, str, Any]]:
        return [c for c in self.calls if c[0] != "GET"]

    def assert_done(self) -> None:
        assert not self.queue, f"requests never made: {self.queue}"


def repo_body(
    name: str = "o/r",
    *,
    id: int = 1,
    admin: bool | None = True,
    archived: bool = False,
    **settings: bool,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": id,
        "full_name": name,
        "archived": archived,
        **{key: True for key in SETTINGS},
        "delete_branch_on_merge": False,
    }
    body.update(settings)
    if admin is not None:
        body["permissions"] = {"admin": admin, "push": admin}
    return body


def error(kind: str, message: str = "failed") -> github.GitHubError:
    return github.GitHubError(kind, message)
