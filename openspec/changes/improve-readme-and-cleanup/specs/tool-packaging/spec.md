# Spec Delta

## MODIFIED Requirements

### Requirement: Source distribution contents
The source distribution SHALL contain `pyproject.toml`, `uv.lock`, `README.md`, `LICENSE`, every `docs/*.md` file, `SECURITY.md` when the repository has one, every packaged module, and the complete test suite including shared fixtures and helpers. It SHALL NOT contain Git metadata, virtual environments, caches, bytecode, temporary or editor files, IDE metadata, `.envrc`, OpenSpec planning files or the removed `cli` package. Documentation files SHALL NOT be added to the wheel.

#### Scenario: Complete test suite in the sdist
- **WHEN** the source distribution is listed
- **THEN** it contains every tracked `tests/*.py` file, including `tests/conftest.py`, `tests/helpers.py` and `tests/organizer_support.py`, and it contains `uv.lock`

#### Scenario: Documentation read by the tests is in the sdist
- **WHEN** the source distribution is listed
- **THEN** it contains every tracked `docs/*.md` file (and `SECURITY.md` when present), so that the documentation tests pass from the extracted sdist

#### Scenario: Documentation is not in the wheel
- **WHEN** the wheel is listed
- **THEN** it contains no `docs/` entry and no `SECURITY.md`, and its file list is otherwise unchanged

#### Scenario: Unwanted files are absent from the sdist
- **WHEN** a source distribution built from a checkout containing `__pycache__` directories, `.pyc` files, `.pytest_cache`, `.mypy_cache` and `.ruff_cache` is listed
- **THEN** no entry is under `.git/`, `.venv/`, `.idea/`, `openspec/`, `src/cli/`, or any cache or `__pycache__/` directory, and no entry ends in `.pyc`, `.pyo` or `~`, or is named `.envrc` or `.DS_Store`
