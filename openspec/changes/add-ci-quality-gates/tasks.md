# Tasks

Conventions:

- **Local** tasks are verified on the workstation.
- **Hosted** tasks (group 10) stay unchecked until the GitHub Actions run has been observed. Local results never verify hosted runner behaviour.
- Never hard-code test counts. Never break the real working tree; negative checks use disposable copies.
- Commits carry no tool attribution trailers.

## 1. Baseline and planning

- [x] 1.1 Verify that the `harden-jwt-decode` archive is a pure rename with its delta synced into `openspec/specs/jwt-decoding/spec.md`, and commit it alone as `chore(openspec): archive harden-jwt-decode change`. Verify: `git show --stat HEAD` lists only the renames and the main spec.
- [x] 1.2 Update the proposal, design, specs and tasks for the approved decisions and commit them as `docs(openspec): propose CI quality gates`. Verify: `openspec validate add-ci-quality-gates --strict` and `openspec validate --all --strict` pass.
- [x] 1.3 Re-verify the runner labels, Python availability, action tag → SHA mappings and the uv 0.14.0 checksums against the sources in design.md sections 4–6. Verify: the values in design.md are unchanged or corrected.

## 2. Python 3.14 baseline

- [x] 2.1 Set `requires-python = ">=3.14"`, Ruff `target-version = "py314"`, mypy `python_version = "3.14"`, and classifiers `3`, `3 :: Only`, `3.14` (remove 3.13) in `pyproject.toml`. Then run `uv lock` without upgrades. Verify: the `uv.lock` diff shows only `requires-python`, resolution markers and removed `cp313` wheel entries, with no package version changes (compared by script).
- [x] 2.2 Recreate `.venv` with Python 3.14 (`uv sync --locked --python 3.14`). Verify: `uv run python -V` reports 3.14.x. No global configuration, interpreter or shell file is changed.
- [x] 2.3 Update `test_wheel_descriptive_metadata` to expect `Requires-Python: >=3.14` and exactly the `3.14` minor classifier. Update the README pipx example (`uv python find 3.14`) and the Development requirement line. Verify: `rg -n '3\.13' pyproject.toml README.md tests src` finds nothing.
- [x] 2.4 Run all local gates under 3.14: `uv lock --check`, `uv sync --locked`, `ruff check .`, `ruff format --check .`, `mypy src tests`, `pytest -q -rs`, `pytest -m packaging -rs`, `uv build`. Fix only genuine findings, without weakening any rule. Verify: all exit 0. Commit as `build(python)!: require Python 3.14 or newer`.

## 3. Pygments security remediation

- [x] 3.1 Run `uv lock --upgrade-package pygments`. Verify: only pygments changes version in `uv.lock` (compared by script), the new version is ≥ 2.20.0, `uv lock --check` passes, `uv audit --locked --preview-features audit-command` exits 0, and all local gates pass. Commit as `build(deps): update pygments to resolve security advisory`.

## 4. Platform-specific tool requirements in tests

- [x] 4.1 Add `ci_mode()` and `require_tool(name, *, required_in_ci)` to `tests/helpers.py`, with tests in `tests/test_fixtures.py`. The tests cover: tool found; missing locally (skip); missing in CI mode when required (fail); missing in CI mode when optional (skip); and `CI` values `""`, `false`, `FALSE`, `0`, `true` and `1`. Verify: the new tests pass.
- [x] 4.2 Parametrise the `rcd` tests in `tests/test_repo_docs.py` over `["bash", "zsh"]`, resolving through `require_tool` (bash always required in CI; zsh required in CI only on macOS). Switch the packaging `uv` fixture to `require_tool("uv", required_in_ci=True)`. Verify: `uv run pytest tests/test_repo_docs.py -rs` passes both shells locally. Run the packaging suite with `CI=true UV_LOCKED=1 UV_PYTHON_PREFERENCE=only-system UV_PYTHON_DOWNLOADS=never UV_PYTHON=<3.14 path>` and confirm it passes with no skips, which shows `UV_LOCKED` does not disturb the fixtures. Commit as `test: enforce platform-specific shell and tool requirements`.

## 5. CI workflow

- [x] 5.1 Create `.github/workflows/ci.yml` with the triggers, concurrency, permissions, environment, pinned actions, checksum selection, interpreter binding, the Quality, Tests (three-entry matrix), Packaging and `CI result` jobs, timeouts and integrity checks from design.md sections 2–8. Verify: actionlint v1.7.12 (`go run …@v1.7.12`) exits 0, and every `uses:` is a 40-hex SHA with a version comment.
- [x] 5.2 Simulate the CI test step locally: `CI=true UV_OFFLINE=1 UV_LOCKED=1 uv run pytest -q -rs`. Verify: exit 0 with no skips, and `git status --porcelain --untracked-files=no` is empty. Commit as `ci: add cross-platform quality and packaging checks`.

## 6. Dependency audit workflow

- [x] 6.1 Create `.github/workflows/audit.yml` (`Dependency audit`) as in design.md sections 1 and 9, with the same uv version and checksum policy, Python 3.14 bound through setup-python, `permissions: contents: read` and a 10 min timeout. Verify: actionlint exits 0.
- [x] 6.2 Confirm the exit codes with uv 0.14.0: a clean run gives 0, an unreachable `--service-url https://audit.invalid/` gives 2, and findings give 1. Use a synthetic stub for findings; never install a vulnerable version. Run the step's shell body with a stub `uv` on `PATH` exiting 0, 1 and 2. Verify: the matching annotation each time, and the exit code propagated. Commit as `ci: audit locked dependencies against OSV`.

## 7. Dependabot

- [x] 7.1 Create `.github/dependabot.yml` as in design.md section 10. Verify: `uvx check-jsonschema --builtin-schema vendor.dependabot .github/dependabot.yml` exits 0, and there is no auto-merge or added permission. Commit as `ci: configure weekly dependency updates`.

## 8. Documentation

- [x] 8.1 Add exactly one CI badge under `# dev-utils`, and extend the Development section: Python 3.14 minimum; setup; gate commands; default and packaging tests; `CI` mode; offline versus network commands; the audit and its runbook; the Dependabot policy; manual repository settings; and tested platforms, limited to what is verified (Python 3.14 locally; hosted platforms are added only after their jobs pass). Verify: `rg -c 'badge.svg' README.md` prints 1, the README tests pass, and the diff touches only the badge, the pipx example and the Development section. Commit as `docs: document CI and dependency maintenance`.

## 9. Negative verification and final local gates

- [x] 9.1 In a disposable copy of the repository (`git worktree add` in `mktemp -d`, removed afterwards), check each of these failures one at a time, reverting between them:
  - a stale lockfile fails `uv lock --check`;
  - a Ruff violation fails;
  - an unformatted file fails the format check;
  - a mypy error fails;
  - a failing assertion fails;
  - an unregistered marker fails collection;
  - `prune tests` in `MANIFEST.in` fails the packaging tests;
  - a removed console script fails the packaging tests;
  - an invalid workflow expression fails actionlint.
  Verify: each check exits non-zero, and `git status` in the real checkout is unchanged.
- [x] 9.2 Check the tool policy and the aggregate. With a `PATH` lacking zsh on this Mac and `CI=true`, the zsh cases fail. Simulating Linux (patching `sys.platform`, via the unit tests in 4.1), they skip. With `CI=true` and no `uv` on `PATH`, the packaging tests fail. Run the `CI result` script with results `success success success`, `success failure success`, `success cancelled success` and `skipped success success`. Verify: only the first case exits 0.
- [x] 9.3 Run the final local gates: `uv lock --check`, `uv sync --locked`, `ruff check .`, `ruff format --check .`, `mypy src tests`, `pytest -q -rs`, `pytest -m packaging -rs`, `uv build`, `uv audit --locked --preview-features audit-command`, `openspec validate --all --strict`, `git diff --check`, actionlint on both workflows, and the Dependabot schema check. Verify: all exit 0, the environment is Python 3.14, and the only `src/` change against `main` is the formatter-required PEP 758 rewrite of two `except` clauses in `jwt_util.py` (no behaviour change).
- [x] 9.4 Push `ci/quality-gates` to `origin` without opening a PR. Verify: `git status -sb` shows the branch in sync with `origin/ci/quality-gates`.

## 10. Revision after the macOS runner shortage on PR #10

- [x] 10.1 Add `env_flag(name)` and the `required` parameter of `require_tool` to `tests/helpers.py`, and resolve the `rcd` shells with `required=shell == "zsh" and env_flag("DEV_UTILS_REQUIRE_ZSH")`. Keep the fzf stub and the real bash/zsh interpreters. Extend the unit tests: zsh missing with the flag set fails (CI or not, Linux or macOS); Linux CI without the flag skips; macOS CI fails; missing locally skips; `CI=false`/`CI=0` skip; flag values `false`/`0` fall back to the normal policy. Verify: `uv run pytest tests/test_fixtures.py tests/test_repo_docs.py -rs` passes, and a run with zsh hidden from `PATH` and `DEV_UTILS_REQUIRE_ZSH=true` fails the zsh cases.
- [x] 10.2 Revise `ci.yml`: remove the macOS matrix entry and the macOS checksum and selection expression; tests run on `ubuntu-24.04` with matrix entries `{python: "3.14", require-zsh: true}` and `{python: "3.15", require-zsh: false}`; job env `DEV_UTILS_REQUIRE_ZSH: ${{ matrix.require-zsh }}`; a step limited to `matrix.require-zsh` installs zsh with `sudo apt-get update` and `sudo apt-get install -y --no-install-recommends zsh` only when `command -v zsh` fails. Simplify `audit.yml` to the Linux checksum. Verify: actionlint exits 0, and the `CI result` script still exits non-zero for failure, cancelled and skipped results.
- [x] 10.3 Create `.github/workflows/macos.yml` (`macOS compatibility`): `workflow_dispatch` only, `permissions: contents: read`, one `Tests (macos-26, Python 3.14)` job with the same pins, macOS arm64 uv checksum, locked install, interpreter and ARM64 architecture checks, offline suite and integrity check as the CI test job. Verify: actionlint on all three workflows exits 0, and the file has no `pull_request`, `push` or `schedule` trigger.
- [x] 10.4 Update the README CI section and tested platforms to distinguish automatic Linux CI (Ubuntu 24.04 x86_64, 3.14 and 3.15, bash and zsh on 3.14), locally verified Apple Silicon macOS (3.14) and the optional manual macOS workflow, with Windows untested; the uv pin note names all three workflows. Run all local gates. Commit in logical commits and push to `ci/quality-gates` (PR #10).

## 11. Hosted verification (observed runs only)

- [x] 11.1 Observe a green `CI` run for the PR head: Quality, `Tests (ubuntu-24.04, Python 3.14)`, `Tests (ubuntu-24.04, Python 3.15)`, Packaging and `CI result`. Check that the logs show the checksum-verified uv 0.14.0, the bound interpreter path, the expected Python minor versions and X64. Check that exactly one CI run started for the commit and that no macOS job was scheduled.
- [x] 11.2 Observe the `-rs` output: on Ubuntu 3.14, zsh is installed (or already present) and both bash and zsh `rcd` tests run with no zsh skip; on Ubuntu 3.15, any zsh skip is reported, not silently dropped; packaging tests ran; integrity checks passed.
- [x] 11.3 Observe a `Dependency audit` run succeed for the PR.
- [x] 11.4 After 11.1 shows the 3.15 job green, add the `Programming Language :: Python :: 3.15` classifier, update `test_wheel_descriptive_metadata` to `[3.14, 3.15]`, and update the README tested-platform line. Run `uv lock --check` and `uv run pytest -m packaging -rs`, then commit separately. Verify: the next hosted run is green.
- [x] 11.5 Record the observed cache behaviour, concurrency behaviour and wall-clock times, labelled as observations.
  - Observed on PR #10, run 51537509922 (head 49f1943): exactly one `CI` run and one `Dependency audit` run per push; no macOS job. Every job verified the pinned uv 0.14.0 Linux checksum and restored the setup-uv cache. Job times: Quality 12 s, Tests 3.14 40 s (zsh 5.9 installed from apt in about 8 s; 778 passed, no skips), Tests 3.15 39 s (774 passed, 4 zsh skips reported), Packaging 21 s (18 passed), CI result 4 s; about 47 s from first job start to `CI result`.
  - Run 51537827466 (head 6cc0598, 3.15 classifier): all five jobs succeeded with the same test outcomes; the audit run 51537827192 succeeded.
  - The previous run 51532340202 was cancelled after `Tests (macos-26, Python 3.14)` was never acquired by a hosted runner; it is not counted as a pass.

## Workflow follow-up

- Post-merge, operational and not a merge prerequisite: the first manual `macOS compatibility` dispatch (GitHub lists dispatch-only workflows once they exist on the default branch), the first push-to-main runs, the badge rendering, the first scheduled audit (Monday 03:30 UTC), and the first Dependabot `uv` and `github-actions` PRs (check whether Dependabot's uv produces a lockfile that passes `uv lock --check`).
- The owner enables Dependency graph, Dependabot alerts and security updates, and later `CI result` as a required check.
- Archive `add-ci-quality-gates` after merge.
