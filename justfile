# Standard developer interface. Run `just` to list recipes; CI runs the same ones.
# Commands run from the checkout with uv; CI also exports UV_LOCKED=1.

default:
    @just --list

# Install locked dependencies (never updates uv.lock)
sync:
    uv sync --locked

# Re-resolve dependencies and update uv.lock
lock:
    uv lock

# Verify uv.lock is consistent with pyproject.toml
lock-check:
    uv lock --check

# Audit locked dependencies against OSV (needs network; see docs/development.md#dependency-auditing)
audit:
    uv audit --locked --preview-features audit-command

# Ruff lint (does not modify files)
lint:
    uv run ruff check .

# Verify formatting (does not modify files)
format-check:
    uv run ruff format --check .

# Apply formatting
format:
    uv run ruff format .

# Static type checks
typecheck:
    uv run mypy src tests

# Default test suite, with uv itself offline (packaging tests are a separate suite)
test:
    UV_OFFLINE=1 uv run pytest -q -rs

# Build, inspect and install the wheel and sdist (resolves runtime dependencies from the index)
test-packaging:
    uv run pytest -m packaging -rs

# Build the sdist and wheel into dist/
build:
    uv build

# Lint, formatting, types and the default tests
check: lint format-check typecheck test

# Reproduce the applicable CI checks locally (CI also runs the tests on Python 3.15, zsh, and the audit workflow)
ci-checks: lock-check sync check test-packaging build
