"""Wheel build and isolated installation (run explicitly: pytest -m packaging).

These tests need ``uv`` and access to the dependency index or a warm uv cache,
so they are excluded from the default test run.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tarfile
import textwrap
import time
import zipfile
from collections.abc import Mapping
from pathlib import Path

import jwt
import pytest
from conftest import CHECKOUT, git
from cryptography.hazmat.primitives.asymmetric import rsa
from helpers import require_tool
from jwt.algorithms import RSAAlgorithm

pytestmark = pytest.mark.packaging


@pytest.fixture(scope="module")
def uv() -> str:
    # Required in CI: the packaging suite must never pass there by skipping.
    return require_tool("uv", required_in_ci=True)


def _unsigned_token() -> str:
    def b64(obj) -> str:
        raw = json.dumps(obj).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    return f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64({'sub': 'test', 'iat': 0})}."


@pytest.fixture(scope="module")
def wheel(uv: str, tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("dist")
    # Build from a copy so the checkout's build/ and egg-info are not touched.
    src = tmp_path_factory.mktemp("src") / "dev-utils"
    shutil.copytree(
        CHECKOUT,
        src,
        ignore=shutil.ignore_patterns(
            ".git", ".venv", ".idea", "dist", "build", "*.egg-info"
        ),
    )
    subprocess.run(
        [uv, "build", "--out-dir", str(out), str(src)],
        check=True,
        capture_output=True,
    )
    wheels = list(out.glob("dev_utils-*.whl"))
    assert len(wheels) == 1
    return wheels[0]


@pytest.fixture(scope="module")
def sdist(wheel: Path) -> Path:
    sdists = list(wheel.parent.glob("dev_utils-*.tar.gz"))
    assert len(sdists) == 1
    return sdists[0]


def test_wheel_licence_metadata(wheel):
    licence_text = (CHECKOUT / "LICENSE").read_text()
    with zipfile.ZipFile(wheel) as zf:
        names = zf.namelist()
        meta = zf.read(next(n for n in names if n.endswith("METADATA"))).decode()
        lic = [n for n in names if n.endswith(".dist-info/licenses/LICENSE")]
        assert len(lic) == 1, names
        assert zf.read(lic[0]).decode() == licence_text
    lines = meta.splitlines()
    assert "License-Expression: MIT" in lines
    assert "License-File: LICENSE" in lines
    assert not any(ln.startswith("Classifier: License ::") for ln in lines)
    assert "MIT License" in licence_text


def test_sdist_licence(sdist):
    with tarfile.open(sdist) as tf:
        names = tf.getnames()
        top = names[0].split("/")[0]
        assert f"{top}/LICENSE" in names
        member = tf.extractfile(f"{top}/PKG-INFO")
        assert member is not None, "PKG-INFO is not a regular file"
        pkg_info = member.read().decode()
    assert "License-Expression: MIT" in pkg_info.splitlines()


def test_wheel_metadata(wheel):
    with zipfile.ZipFile(wheel) as zf:
        names = zf.namelist()
        ep = next(n for n in names if n.endswith("entry_points.txt"))
        entry_points = zf.read(ep).decode()
        meta = zf.read(next(n for n in names if n.endswith("METADATA"))).decode()
    scripts = [
        line.split("=")[0].strip()
        for line in entry_points.split("[console_scripts]")[1].splitlines()
        if "=" in line
    ]
    assert sorted(scripts) == ["git-branch-cleanup", "jwt-decode", "repo"]
    assert "git-clean " not in entry_points and "repo1" not in entry_points
    requires = [ln for ln in meta.splitlines() if ln.startswith("Requires-Dist:")]
    for forbidden in (
        "pytest",
        "ruff",
        "mypy",
        "invoke",
        "typer",
        "plumbum",
        "parse",
        "gitpython",
        "rich",
    ):
        assert not any(forbidden in r.lower() for r in requires), requires
    # Exactly the two runtime dependencies, with no environment markers.
    names_only = sorted(
        re.split(r"[<>=!~ ;]", r.removeprefix("Requires-Dist: "), maxsplit=1)[0]
        for r in requires
    )
    assert names_only == ["click", "pyjwt[crypto]"], requires
    assert not any(";" in r for r in requires), requires
    assert "jwt_util.py" in names
    for package in ("git_branch_cleanup", "git_common", "repo_organizer"):
        assert any(n.startswith(f"{package}/") for n in names), package
    assert not any(n.startswith(("tests/", "cli/", "repo/")) for n in names)
    legacy = {
        "setup.py",
        "Pipfile",
        "Pipfile.lock",
        "Makefile",
        "main.py",
        "tasks.py",
    }
    assert not any(n.rsplit("/", 1)[-1] in legacy for n in names)


@pytest.fixture(scope="module")
def venv(uv: str, wheel: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    env_dir = tmp_path_factory.mktemp("venv") / "env"
    subprocess.run([uv, "venv", "-q", str(env_dir)], check=True)
    subprocess.run(
        [
            uv,
            "pip",
            "install",
            "-q",
            "--python",
            str(env_dir / "bin" / "python"),
            str(wheel),
        ],
        check=True,
    )
    return env_dir


def _run(
    venv: Path,
    cmd: str,
    *args: str,
    cwd: Path,
    stdin: str | None = None,
    extra_env: Mapping[str, str] | None = None,
):
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("PYTHONPATH", "VIRTUAL_ENV") and not k.lower().endswith("_proxy")
    }
    env["PATH"] = f"{venv / 'bin'}{os.pathsep}{env.get('PATH', '')}"
    env.update(extra_env or {})
    return subprocess.run(
        [str(venv / "bin" / cmd), *args],
        cwd=cwd,
        env=env,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


def test_installed_commands_run_outside_checkout(venv, repo, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    assert not outside.resolve().is_relative_to(CHECKOUT)

    help_ = _run(venv, "git-branch-cleanup", "--help", cwd=outside)
    assert help_.returncode == 0 and "read-only preview" in help_.stdout

    repo.merged_gone("feature/login")
    git(repo.path, "update-ref", "-d", "refs/remotes/origin/feature/login")
    preview = _run(venv, "git-branch-cleanup", cwd=repo.path)
    assert preview.returncode == 0, preview.stderr
    assert "feature/login" in preview.stdout
    assert "Summary:" in preview.stdout

    jwt_help = _run(venv, "jwt-decode", "--help", cwd=outside)
    assert jwt_help.returncode == 0
    decoded = _run(venv, "jwt-decode", _unsigned_token(), cwd=outside)
    assert decoded.returncode == 0, decoded.stderr
    assert "=== Header ===" in decoded.stdout and '"sub": "test"' in decoded.stdout
    assert decoded.stderr == (
        "WARNING: Signature not verified. Do not trust these claims.\n"
    )

    # The installed packages are imported from the venv, not the checkout.
    where = _run(
        venv,
        "python",
        "-c",
        "import git_branch_cleanup, git_common, jwt_util, repo_organizer; "
        "[print(m.__file__) for m in "
        "(git_branch_cleanup, git_common, jwt_util, repo_organizer)]",
        cwd=outside,
    )
    assert len(where.stdout.splitlines()) == 4, where.stderr
    for line in where.stdout.splitlines():
        assert Path(line).resolve().is_relative_to(venv.resolve()), line


def test_installed_repo_command(venv, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    root = tmp_path / "code root"
    flat = root / "flat-repo"
    hierarchical = root / "github.com" / "team" / "deep-repo"
    for path in (flat, hierarchical):
        path.mkdir(parents=True)
        git(path, "init", "-q", "-b", "main")
        git(path, "commit", "-q", "--allow-empty", "-m", "init")

    help_ = _run(venv, "repo", "--help", cwd=outside)
    assert help_.returncode == 0
    for word in ("ls", "status", "clone", "pull", "--root", "--layout"):
        assert word in help_.stdout

    listing = _run(venv, "repo", "--root", str(root), "ls", cwd=outside)
    assert listing.returncode == 0, listing.stderr
    assert listing.stdout == f"{flat}\n{hierarchical}\n"

    status = _run(venv, "repo", "--root", str(root), "status", cwd=outside)
    assert status.returncode == 0, status.stderr
    assert "Summary: 2 repositories" in status.stdout

    dry = _run(venv, "repo", "--root", str(root), "pull", "--dry-run", cwd=outside)
    assert dry.returncode == 0, dry.stderr
    assert "Dry run:" in dry.stdout


# ---- installed jwt-decode with an injected offline transport ------------------

#: Loaded by the installed interpreter through PYTHONPATH. It records and
#: refuses every host-name resolution and socket connection, ignores the
#: operating system's proxy settings, and replaces the TLS connection with a
#: fake socket serving the canned JWKS in JWT_TEST_JWKS (or refuses it when
#: that is unset). urllib, http.client, key selection and jwt.decode all run
#: for real inside the installed command.
OFFLINE_SITECUSTOMIZE = textwrap.dedent(
    """
    import http.client
    import io
    import os
    import socket
    import urllib.request

    _LOG = os.environ["JWT_TEST_LOG"]


    def _record(event):
        with open(_LOG, "a", encoding="utf-8") as log:
            log.write(event + "\\n")


    def _refuse(name):
        def refuse(*args, **kwargs):
            _record(name)
            raise OSError("network access is disabled in this test")

        return refuse


    socket.getaddrinfo = _refuse("getaddrinfo")
    socket.gethostbyname = _refuse("gethostbyname")
    socket.create_connection = _refuse("create_connection")
    socket.socket.connect = _refuse("socket.connect")
    socket.socket.connect_ex = _refuse("socket.connect_ex")
    urllib.request.getproxies = urllib.request.getproxies_environment


    class _CannedSocket:
        def __init__(self, data):
            self._data = data

        def sendall(self, data):
            pass

        def makefile(self, *args, **kwargs):
            return io.BytesIO(self._data)

        def close(self):
            pass


    def _connect(self):
        _record(f"connect {self.host}:{self.port}")
        path = os.environ.get("JWT_TEST_JWKS")
        if path is None:
            raise ConnectionRefusedError("refused by the test transport")
        with open(path, "rb") as body_file:
            body = body_file.read()
        head = (
            "HTTP/1.1 200 OK\\r\\nContent-Type: application/json\\r\\n"
            f"Content-Length: {len(body)}\\r\\n\\r\\n"
        )
        self.sock = _CannedSocket(head.encode() + body)


    http.client.HTTPSConnection.connect = _connect
    _record("loaded")
    """
)

JWKS_HOST = "idp.example.invalid"
JWKS_URL = f"https://{JWKS_HOST}/.well-known/jwks.json"
SENTINEL = "s3ntinel-pkg-41c7"


def _rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="module")
def signing_key() -> rsa.RSAPrivateKey:
    return _rsa_key()


def _signed_token(key: rsa.RSAPrivateKey) -> str:
    now = int(time.time())
    claims = {"sub": "installed", "aud": "my-api", "iat": now, "exp": now + 300}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"})


class Offline:
    """Runs the installed jwt-decode through the injected transport."""

    def __init__(self, venv: Path, tmp_path: Path) -> None:
        self.venv = venv
        self.cwd = tmp_path / "elsewhere"
        self.cwd.mkdir()
        shim = tmp_path / "shim"
        shim.mkdir()
        (shim / "sitecustomize.py").write_text(OFFLINE_SITECUSTOMIZE)
        self.log = tmp_path / "network.log"
        self.env = {"PYTHONPATH": str(shim), "JWT_TEST_LOG": str(self.log)}

    def serve(self, key: rsa.RSAPrivateKey, tmp_path: Path) -> None:
        jwk = RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
        jwk.update(kid="k1", use="sig", alg="RS256")
        body = tmp_path / "jwks.json"
        body.write_text(json.dumps({"keys": [jwk]}))
        self.env["JWT_TEST_JWKS"] = str(body)

    def run(self, *args: str, stdin: str | None = None):
        if self.log.exists():
            self.log.unlink()
        return _run(
            self.venv,
            "jwt-decode",
            *args,
            cwd=self.cwd,
            stdin=stdin,
            extra_env=self.env,
        )

    def events(self) -> list[str]:
        return self.log.read_text().splitlines()


@pytest.fixture
def offline(venv: Path, tmp_path: Path) -> Offline:
    return Offline(venv, tmp_path)


def _verify_args(*extra: str) -> list[str]:
    return ["--verify", "--jwks", f"{JWKS_URL}?t={SENTINEL}", "--aud", "my-api", *extra]


def test_installed_command_verifies_offline(offline, signing_key, tmp_path):
    offline.serve(signing_key, tmp_path)
    token = _signed_token(signing_key)
    result = offline.run(*_verify_args(), stdin=token)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert '"kid": "k1"' in result.stdout and '"sub": "installed"' in result.stdout
    assert offline.events() == ["loaded", f"connect {JWKS_HOST}:443"]


def test_installed_command_rejects_another_keys_signature(
    offline, signing_key, tmp_path
):
    offline.serve(signing_key, tmp_path)
    token = _signed_token(_rsa_key())
    result = offline.run(*_verify_args(), stdin=token)
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == "Error: Signature verification failed\n"
    assert offline.events() == ["loaded", f"connect {JWKS_HOST}:443"]


def test_installed_command_reports_refused_connection(offline, signing_key):
    token = _signed_token(signing_key)
    result = offline.run(*_verify_args(), stdin=token)
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == (
        "Error: Could not retrieve the JWKS from the --jwks URL "
        "(connection failed, timed out or returned an HTTP error)\n"
    )
    assert SENTINEL not in result.stderr
    assert offline.events() == ["loaded", f"connect {JWKS_HOST}:443"]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (
            ["TOKEN", SENTINEL],
            "Error: Got unexpected extra arguments (not shown). Pass at most one "
            "TOKEN argument, or use --file or standard input.\n",
        ),
        (
            ["--file", f"{SENTINEL}.jwt"],
            "Error: Invalid value for '--file': cannot open the file: "
            "No such file or directory\n",
        ),
        ([f"--{SENTINEL}"], "Error: No such option (not shown).\n"),
        (
            [f"--jwk=https://user:{SENTINEL}@{JWKS_HOST}/"],
            # Click's suggestions vary between versions; the installed
            # environment resolves the newest Click allowed by the wheel.
            "Error: No such option (not shown).",
        ),
        (
            [f"--verify={SENTINEL}", "TOKEN"],
            "Error: Option '--verify' does not take a value.\n",
        ),
        (
            ["--aud", SENTINEL, "TOKEN"],
            "Error: --aud requires --verify. Add --verify --jwks URL, or remove it.\n",
        ),
    ],
    ids=["extra-argument", "missing-file", "unknown-option", "typo", "flag", "aud"],
)
def test_installed_command_usage_errors_do_not_echo_values(
    offline, signing_key, args, message
):
    token = _signed_token(signing_key)
    result = offline.run(*(token if a == "TOKEN" else a for a in args))
    assert result.returncode == 2
    assert result.stdout == ""
    last = result.stderr.splitlines(keepends=True)[-1]
    assert last.startswith(message), result.stderr
    for secret in (SENTINEL, token):
        assert secret not in result.stdout
        assert secret not in result.stderr
    assert offline.events() == ["loaded"]


def _metadata(wheel: Path) -> str:
    with zipfile.ZipFile(wheel) as zf:
        name = next(n for n in zf.namelist() if n.endswith(".dist-info/METADATA"))
        return zf.read(name).decode()


def test_wheel_descriptive_metadata(wheel: Path) -> None:
    meta = _metadata(wheel)
    headers, _, body = meta.partition("\n\n")
    lines = headers.splitlines()
    assert "Name: dev-utils" in lines
    assert "Version: 0.1.0" in lines
    assert "Requires-Python: >=3.14" in lines
    assert (
        "Summary: Command-line utilities for Git repository management, safe "
        "branch cleanup and JWT inspection and verification."
    ) in lines
    assert "Description-Content-Type: text/markdown" in lines
    assert body.startswith((CHECKOUT / "README.md").read_text()[:200])
    assert "Project-URL: Repository, https://github.com/codespider/dev-utils" in lines
    assert (
        "Project-URL: Issues, https://github.com/codespider/dev-utils/issues" in lines
    )
    assert any(ln.startswith("Keywords: ") for ln in lines)
    classifiers = [
        ln.removeprefix("Classifier: ") for ln in lines if ln.startswith("Classifier: ")
    ]
    assert "Programming Language :: Python :: 3.14" in classifiers
    assert "Programming Language :: Python :: 3 :: Only" in classifiers
    minors = [
        c for c in classifiers if c.startswith("Programming Language :: Python :: 3.")
    ]
    assert minors == [
        "Programming Language :: Python :: 3.14",
        "Programming Language :: Python :: 3.15",
    ], classifiers
    assert not any(
        c.startswith(("License ::", "Operating System ::", "Development Status ::"))
        for c in classifiers
    )


def _sdist_names(sdist: Path) -> list[str]:
    with tarfile.open(sdist) as tf:
        return [name.split("/", 1)[1] for name in tf.getnames() if "/" in name]


def test_sdist_contains_complete_test_suite(sdist: Path) -> None:
    names = set(_sdist_names(sdist))
    tests = {f"tests/{p.name}" for p in (CHECKOUT / "tests").glob("*.py")}
    assert {
        "tests/conftest.py",
        "tests/helpers.py",
        "tests/organizer_support.py",
    } <= tests
    assert tests <= names, sorted(tests - names)
    for required in (
        "pyproject.toml",
        "uv.lock",
        "README.md",
        "LICENSE",
        "src/jwt_util.py",
    ):
        assert required in names, required


def test_sdist_contains_documentation(sdist: Path) -> None:
    """The guides read by the default test suite ship with the sdist."""
    names = set(_sdist_names(sdist))
    docs = {f"docs/{p.name}" for p in (CHECKOUT / "docs").glob("*.md")}
    assert {"docs/repo.md", "docs/development.md"} <= docs
    assert docs <= names, sorted(docs - names)
    if (CHECKOUT / "SECURITY.md").exists():
        assert "SECURITY.md" in names


def test_wheel_contains_no_documentation(wheel: Path) -> None:
    with zipfile.ZipFile(wheel) as zf:
        names = zf.namelist()
    assert not [n for n in names if n.startswith("docs/") or "/docs/" in n]
    assert not [n for n in names if n.endswith(("SECURITY.md", "README.md"))]
    top_level = {n.split("/", 1)[0] for n in names if not n.startswith("dev_utils-")}
    assert top_level == {
        "git_branch_cleanup",
        "git_common",
        "repo_organizer",
        "jwt_util.py",
    }


def test_sdist_excludes_generated_and_local_files(sdist: Path) -> None:
    # The sdist is built from a copy of the working checkout, which normally
    # contains caches, bytecode and local configuration.
    for name in _sdist_names(sdist):
        parts = name.split("/")
        assert not any(
            p
            in {
                "__pycache__",
                ".pytest_cache",
                ".mypy_cache",
                ".ruff_cache",
                ".idea",
                ".venv",
                ".git",
                "openspec",
                ".claude",
            }
            for p in parts
        ), name
        assert not name.startswith("src/cli"), name
        assert not name.endswith((".pyc", ".pyo", "~", ".swp")), name
        assert parts[-1] not in {".envrc", ".DS_Store"}, name


@pytest.fixture(scope="module")
def rebuilt_wheel(
    uv: str, sdist: Path, tmp_path_factory: pytest.TempPathFactory
) -> Path:
    """A wheel built from the extracted sdist, without the checkout."""
    extracted = tmp_path_factory.mktemp("sdist-src")
    with tarfile.open(sdist) as tf:
        tf.extractall(extracted, filter="data")
    (source,) = extracted.iterdir()
    out = tmp_path_factory.mktemp("rebuilt")
    subprocess.run(
        [uv, "build", "--wheel", "--out-dir", str(out), str(source)],
        check=True,
        capture_output=True,
    )
    (rebuilt,) = out.glob("dev_utils-*.whl")
    return rebuilt


def test_wheel_rebuilt_from_sdist_matches(wheel: Path, rebuilt_wheel: Path) -> None:
    def contents(path: Path) -> tuple[list[str], str]:
        with zipfile.ZipFile(path) as zf:
            names = sorted(zf.namelist())
            ep = zf.read(next(n for n in names if n.endswith("entry_points.txt")))
        return names, ep.decode()

    assert contents(rebuilt_wheel) == contents(wheel)
    assert _metadata(rebuilt_wheel) == _metadata(wheel)


def test_wheel_contains_settings_package(wheel: Path) -> None:
    with zipfile.ZipFile(wheel) as zf:
        names = set(zf.namelist())
    for module in ("__init__", "cli", "config", "github", "service"):
        assert f"repo_organizer/settings/{module}.py" in names, module
    assert "repo_organizer/settings/default.toml" in names


def test_installed_settings_command(venv, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    help_ = _run(venv, "repo", "settings", "--help", cwd=outside)
    assert help_.returncode == 0, help_.stderr
    for word in ("audit", "plan", "apply"):
        assert word in help_.stdout

    # End to end through the installed command with a stand-in `gh`.
    body = json.dumps(
        {
            "id": 7,
            "full_name": "o/r",
            "archived": False,
            "delete_branch_on_merge": False,
            "permissions": {"admin": True},
        }
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(f"#!/bin/sh\nprintf 'HTTP/2.0 200 OK\\r\\n\\r\\n%s' '{body}'\n")
    gh.chmod(0o755)
    plan = _run(
        venv,
        "repo",
        "settings",
        "plan",
        "o/r",
        "--baseline-only",
        cwd=outside,
        extra_env={
            "PATH": f"{bin_dir}{os.pathsep}{venv / 'bin'}{os.pathsep}/usr/bin:/bin"
        },
    )
    assert plan.returncode == 0, plan.stderr
    assert "delete_branch_on_merge" in plan.stdout and "false -> true" in plan.stdout
    audit = _run(
        venv,
        "repo",
        "settings",
        "audit",
        "o/r",
        "--baseline-only",
        cwd=outside,
        extra_env={
            "PATH": f"{bin_dir}{os.pathsep}{venv / 'bin'}{os.pathsep}/usr/bin:/bin"
        },
    )
    assert audit.returncode == 3
