# Design: Add CI quality gates

See `proposal.md` for the motivation and scope. The requirements are in `specs/continuous-integration`, `specs/dependency-maintenance`, `specs/developer-tooling` and `specs/tool-packaging`.

Labels used below: **[V]** = verified on 2026-12-24 by running a command or reading an authoritative source; **[A]** = assumption to confirm during implementation or hosted runs; **[E]** = estimate.

## Context

### Baseline before this change (checkout `485d430`)

| Item | State |
|---|---|
| Python | `requires-python = ">=3.13"`. Ruff `py313`, mypy `3.13`. Local `.venv` on 3.13 **[V]** |
| uv | 0.14.0 locally. `uv.lock` is `version = 1`, `revision = 5`, 20 packages, with a resolution split at 3.15 (`cffi` 2.0.0 below 3.15, 2.1.1 from 3.15) **[V]** |
| Gates | All nine documented gates pass **[V]** |
| Tests | **734** default, **18** packaging, **752** in total. No skips locally **[V]** |
| `.github/` | Absent **[V]** |
| Repository | `codespider/dev-utils`, **public**, default branch `main`. Actions enabled, SHA pinning not enforced at repository level **[V]** |

### Python 3.14 baseline (approved decision D1)

The minimum supported Python becomes 3.14: `requires-python`, Ruff `target-version = "py314"`, mypy `python_version = "3.14"`, and the classifiers (3.14 now; 3.15 after the hosted job passes; 3.13 removed).

- Interpreters available locally **[V]**: Homebrew `python3.14` (3.14.11) and `python3.15` (3.15.3), and uv-managed 3.14.7.
- The local `.venv` is recreated with 3.14 through `uv sync --python 3.14`. There are no global changes and no `.python-version` file; `requires-python` alone makes uv choose ≥ 3.14.
- **Lockfile churn** (dry run in a temporary copy) **[V]**: only `requires-python` and the removal of the `cp313` wheel entries for `cffi`, `librt` and `mypy` (50 lines removed). No package version changes. The `cffi` split at 3.15 remains.
- Archived OpenSpec changes and historical text stay as they are. Only the active `tool-packaging` requirement changes, through the delta.

### Existing test isolation (kept unchanged)

- `tests/conftest.py`: the `isolated_git` autouse fixture strips `GIT_*`, uses a temporary `HOME`/`XDG_CONFIG_HOME`/`GIT_CONFIG_GLOBAL`, sets `GIT_CONFIG_NOSYSTEM=1` and `GIT_TERMINAL_PROMPT=0`, and writes `init.defaultBranch=main`, a user identity and `commit.gpgsign=false`. `guard()` refuses paths outside the pytest base temp directory or inside the checkout. This is independent of the runner's Git defaults and identity.
- `tests/test_jwt_decode.py`: the `network_guard` autouse fixture refuses `getaddrinfo`, `gethostbyname`, `create_connection`, `socket.connect` and `connect_ex`, and **fails at teardown** on any attempt. It strips `*_proxy` variables and neutralises macOS `_scproxy`. HTTPS is simulated, and keys are synthetic.
- `tests/test_packaging.py`: an injected `sitecustomize` shim refuses real sockets in the installed `jwt-decode` and serves a canned JWKS.
- Clone tests use local bare remotes through `insteadOf`. The one `github.com` URL asserts that no Git call is made.
- Timestamps use `tz=UTC`. Discovery sorting uses `casefold()`.

`UV_OFFLINE=1` controls only uv's own index access. It is **not** an application network sandbox. The application-level guarantees come from the fixtures above.

### Portability review

| Concern | Finding | Action |
|---|---|---|
| bash / zsh | Ubuntu 24.04 image: bash 5.2, **no zsh** **[V]**. macOS 26 arm64 image: `/bin/bash` 3.2.57 and `/bin/zsh` **[V]** | Tool policy (Decision 11). The designated Ubuntu 3.14 job installs zsh with apt if it is missing |
| fzf | Not on either image **[V]**. Tests use a stub. `test_rcd_without_fzf` skips only if a system fzf exists in `/usr/bin` or `/bin` | Keep. `-rs` shows the reason |
| BSD and GNU utilities | Only `grep -F --`, `head -n 1` and `cat` (in the stub) **[V]** | None |
| Case sensitivity | No test relies on names that differ only by case **[V]** | Verified locally on APFS; the optional macOS workflow confirms it on a hosted runner **[A]** |
| Permissions | `no_access` skips as root. Runners run as non-root `runner` **[A]** | Hosted `-rs` output must show no such skip |
| Temporary directories | `guard()` resolves symlinks (`/var` → `/private/var`) **[V]** | None |
| Spaces in paths | Covered by `"my repo"` and `"code root"` **[V]** | None |
| Git | Both images ship 2.56.1 **[V]**. Needs ≥ 2.28 | Logged |
| Locale, time zone, line endings | No locale-sensitive assertions; UTC rendering; LF only on Linux and macOS **[V]** | None |
| Windows | POSIX shells, `bin/` venv paths, `chmod` | Out of scope. Documented as not tested |

## Goals / Non-Goals

**Goals:** one readable primary workflow; independent, concurrently running jobs; one aggregate check that is safe to require later; identical commands locally and in CI; the same result with a cold or warm cache; fork and Dependabot PRs work with zero secrets; every downloaded tool verified.

**Non-Goals (design-level):** composite or reusable workflows, artifact upload, job outputs, provenance and attestations, and matrix generation from `pyproject.toml`.

## Decisions

### 1. Workflow files

| File | Purpose | Triggers |
|---|---|---|
| `.github/workflows/ci.yml` (`CI`) | Required verification | `pull_request` → `main`; `push` → `main`; `workflow_dispatch` |
| `.github/workflows/audit.yml` (`Dependency audit`) | Advisory scan | `pull_request` → `main` limited to `pyproject.toml`, `uv.lock` and `.github/workflows/audit.yml`; `push` → `main`; `schedule` `30 3 * * 1` (Monday 03:30 UTC = 09:00 IST); `workflow_dispatch` |
| `.github/dependabot.yml` | Update proposals | n/a |

The audit is a separate workflow (D2) because it depends on an external service and on advisories published after a commit. Keeping it apart keeps `CI result` deterministic and avoids scheduling the matrix.

### 2. CI job architecture (five jobs)

```mermaid
flowchart LR
  subgraph ci.yml [CI]
    Q["Quality<br/>lock · ruff · format · mypy<br/>ubuntu-24.04 · 3.14"]
    T1["Tests · ubuntu-24.04 · 3.14"]
    T2["Tests · ubuntu-24.04 · 3.15"]
    P["Packaging<br/>pytest -m packaging · uv build<br/>ubuntu-24.04 · 3.14"]
    R{{"CI result<br/>if: always()"}}
    Q --> R
    T1 --> R
    T2 --> R
    P --> R
  end
  subgraph audit.yml [Dependency audit]
    A["Dependency audit<br/>ubuntu-24.04 · 3.14"]
  end
  subgraph macos.yml [macOS compatibility · manual dispatch only]
    M["Tests · macos-26 · 3.14"]
  end
```

There are no `needs:` among Quality, Tests and Packaging, so they run concurrently and one failure never hides another. PR display names:

- `Quality (lint, format, types)`
- `Tests (ubuntu-24.04, Python 3.14)`, `Tests (ubuntu-24.04, Python 3.15)`
- `Packaging (build, install, inspect)`
- `CI result`
- separately, `Dependency audit` and, when dispatched manually, `Tests (macos-26, Python 3.14)` in `macOS compatibility`

**Common setup in each checkout job:**

1. `actions/checkout` with `persist-credentials: false`.
2. `actions/setup-python` (id `py`) with the job's Python.
3. `astral-sh/setup-uv` with `version: 0.14.0`, the workflow's platform `checksum`, `require-checksums: true`, `python-version` and `enable-cache: true`.
4. **Bind:** write `UV_PYTHON=${{ steps.py.outputs.python-path }}` to `$GITHUB_ENV`, passed through `env:`.
5. **Environment:** print `python --version`, `uv --version`, `git --version` and `uname -srm`, plus `$UV_PYTHON` and `uv python find`, which are printed for diagnosis only. Paths may differ by symlinks, and once a project `.venv` exists `uv python find` resolves to it. The enforced check is the post-sync *Check interpreter* step.

**Quality:** `uv lock --check` → `uv sync --locked` (id `sync`) → *Check interpreter* → `uv run ruff check .` → `uv run ruff format --check .` → `uv run mypy src tests`. The three checks use `if: ${{ !cancelled() && steps.sync.outcome == 'success' }}`, so all three report after an independent failure, and none runs after a failed setup.

**Tests:** `strategy.fail-fast: false` with an explicit `include` list:

| runner | python | require-zsh |
|---|---|---|
| ubuntu-24.04 (X64) | 3.14 | true |
| ubuntu-24.04 (X64) | 3.15 | false |

Steps: setup → (only when `matrix.require-zsh`) install zsh if `command -v zsh` fails, using `sudo apt-get update` and `sudo apt-get install -y --no-install-recommends zsh` → `uv sync --locked` → *Check interpreter* (it also asserts `RUNNER_ARCH` is `X64`) → `uv run pytest -q -rs` with `UV_OFFLINE: "1"` on that step only. The job env sets `DEV_UTILS_REQUIRE_ZSH: ${{ matrix.require-zsh }}`, so the 3.14 job fails rather than skips if zsh is unavailable.

**macOS compatibility (`macos.yml`):** `workflow_dispatch` only. One job, `Tests (macos-26, Python 3.14)`, with the same steps as a test-matrix job: the macOS uv checksum, `EXPECTED_ARCH: ARM64`, `UV_LOCKED`, the offline default suite with `-rs`, and the integrity check. Under `CI`, bash and zsh are required on macOS. It has no `needs` relationship with `ci.yml` and is not part of `CI result`; a failure is visible only in its own run.

**Why macOS left required CI:** on PR #10 the first revision's required `Tests (macos-26, Python 3.14)` job was never acquired by a hosted runner. GitHub reported: "The job was not acquired by Runner of type hosted even after multiple attempts. Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times." It was cancelled after about 15 minutes with zero steps run. A manual re-run stayed queued for over 15 minutes and was cancelled when this revision superseded it. `CI result` correctly failed both times. Routine validation therefore depends only on Ubuntu runners.

**Packaging:** setup → `uv sync --locked` → *Check interpreter* → `uv run pytest -m packaging -rs` → `uv build`. `uv build` writes the ignored `dist/` directory, which is not uploaded and is discarded with the runner.

**Working-tree integrity (every checkout job, last step):** `if: ${{ !cancelled() }}`. It runs `git status --porcelain=v1 --untracked-files=no`; if that prints anything, it prints the list and exits 1. This covers staged *and* unstaged changes to tracked files. Untracked and ignored files (`dist/`, `.venv`, caches, `*.egg-info`) cannot cause false failures. If the checkout itself failed, the job fails there, and the integrity step reports an error that is harmless.

**Check interpreter step:**

```bash
uv run python -c 'import os, sys, platform; exp = tuple(map(int, os.environ["EXPECTED_PYTHON"].split("."))); assert sys.version_info[:2] == exp, sys.version; print(sys.executable, sys.version, platform.machine())'
```

`EXPECTED_PYTHON` is supplied from the matrix value via `env:`. This verifies the interpreter used by `uv sync` and `uv run`. pytest runs in that same environment. The packaging fixture's `uv venv` and the installed commands use `UV_PYTHON`, which is bound to the same interpreter. The packaging metadata test asserts `Requires-Python: >=3.14`, and creating a venv with any older interpreter would fail installation.

**CI result:** `needs: [quality, tests, packaging]`, `if: ${{ always() }}`. It has no checkout, no setup and no install. A single step reads `${{ join(needs.*.result, ' ') }}` through `env:` and exits 1 unless every value is `success`.

- `always()` is used, not `!cancelled()`, because a *skipped* required check counts as passing in branch protection.
- A comment reminds maintainers to add new required jobs to `needs`.

### 3. Triggers, concurrency and timeouts

```yaml
concurrency:
  group: ci-${{ github.event_name }}-${{ github.event.pull_request.number || github.run_id }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

- `push` is limited to `main`, so a branch with an open PR is built once per commit.
- PR runs cancel superseded runs of the *same* PR only. Push-to-main and dispatch runs have unique groups and are never cancelled.
- Timeouts: Quality 10 min, Tests 20 min, Packaging 15 min, CI result 5 min, Audit 10 min. No `continue-on-error`.

### 4. Runners and Python versions

- **Labels [V]** (GitHub-hosted runners reference): `ubuntu-24.04` is x64 (and the current `ubuntu-latest`), used by all required jobs; `macos-26` is arm64 (M1, 3 CPU; the current `macos-latest`), used only by the manual macOS workflow. Explicit labels avoid silent image migrations. Each job checks `runner.arch` at run time.
- **Interpreters [V]** (`actions/python-versions` manifest): 3.14.11 and 3.15.3 are available for linux-24.04-x64 and darwin-arm64. Identical patch versions across platforms are not required. There are no pre-release, free-threaded or PyPy builds.
- **Not tested:** Ubuntu arm64, Ubuntu 26.04 (D11 declined), macOS Intel, Windows.

### 5. Action pins [V]

Re-resolved on 2026-12-24 with `gh api repos/<repo>/releases/latest` and `gh api repos/<repo>/git/ref/tags/<tag>`. All three are lightweight tags pointing at commits. Each repository is the official, non-archived repository of its organisation.

| Action | Release | Commit SHA |
|---|---|---|
| `actions/checkout` | v7.0.1 | `3d3c42e5aac5ba805825da76410c181273ba90b1` |
| `actions/setup-python` | v7.1.0 | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` |
| `astral-sh/setup-uv` | v10.4.2 (latest) | `36300bab3f61b84e19f32b6bd26b7897f3c7e951` |

The local linter is actionlint v1.7.12, commit `914e7df21a07ef503a81201c76d2b11c789d3fca` **[V]**.

### 6. uv 0.14.0 with mandatory checksums (D4)

- **No setup-uv release bundles 0.14.0 checksums [V].** In `src/download/checksum/known-checksums.json`, the newest entry is 0.13.12 for v10.4.2, v10.4.1 and v10.4.0. v10.4.2 is the latest release.
- **How setup-uv verifies [V]** (`src/download/checksum/checksum.ts` and `download-version.ts` at v10.4.2):
  - it downloads `uv-<arch>-<platform>.tar.gz` (from the Astral mirror by default, otherwise GitHub releases);
  - it computes the SHA-256 of that archive and compares it with the `checksum` input;
  - with `require-checksums: true` it fails if neither a provided nor a bundled checksum exists, and it requires 64 lowercase hex characters.
- **Pinned values**, each confirmed by three independent observations on 2026-12-24 **[V]**:
  1. the release's `<asset>.sha256` file (`gh release download 0.14.0 -R astral-sh/uv`);
  2. GitHub's asset `digest` field (`gh api repos/astral-sh/uv/releases/tags/0.14.0`);
  3. a local `shasum -a 256` of the downloaded archive.

  | Platform key | Archive | SHA-256 |
  |---|---|---|
  | `x86_64-unknown-linux-gnu` | `uv-x86_64-unknown-linux-gnu.tar.gz` | `5ef099434875a9c9178db4c6d058b829f9b0619aaf9258ee38dec848acc216b9` |
  | `aarch64-apple-darwin` | `uv-aarch64-apple-darwin.tar.gz` | `9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1` |

- **Workflow wiring:** each workflow pins only the checksum for the platform it runs on, as a workflow-level `env` constant with a comment naming the source: `PINNED_UV_SHA256_LINUX_X64` in `ci.yml` and `audit.yml`, and `PINNED_UV_SHA256_MACOS_ARM64` in `macos.yml`. A runner of any other OS or architecture fails closed with a checksum mismatch. Every workflow uses `require-checksums: true`. Nothing fetches checksums at run time.
- **Updating uv:** bump `version` and the checksums in all three workflows together, re-verifying with the same three sources. Dependabot does not update them.

### 7. Interpreter and lockfile control (D10)

- Workflow-level env: `UV_PYTHON_DOWNLOADS: never` and `UV_PYTHON_PREFERENCE: only-system`. Job-level env: `UV_LOCKED: "1"` in Quality, Tests and Packaging.
- `UV_PYTHON` is set first by `setup-uv`'s `python-version` (the minor version, which also feeds the cache key). It is then *overwritten* with the exact setup-python executable path, so no other system interpreter can satisfy the request.
- `uv lock --check` and `uv sync --locked` stay explicit. `UV_LOCKED` additionally makes every implicit sync in `uv run` assert that the lockfile is current, and it never re-locks.
- **UV_LOCKED and the packaging fixtures:** the fixtures run `uv build` on a copy of the source tree (which contains a consistent `uv.lock`), plus `uv venv` and `uv pip install <wheel>`. These are verified locally under `UV_LOCKED=1` (task 4.2). If any is affected, `UV_LOCKED` moves to step scope.

### 8. Caching

- `setup-uv` native cache (`enable-cache: true`). Its key **[V, docs/caching.md]** includes architecture, platform, OS version, Python version, cache options and the hash of `**/pyproject.toml` and `**/uv.lock`. No custom keys are needed.
- Only uv's download and build cache is stored. `cache-python: false` and `prune-cache: false`. Nothing else is cached: no `.venv`, credentials, temporary test files or `dist/`.
- Installation is always from the hashed `uv.lock`, so a cache can only speed things up. Quality and Packaging share a key.

### 9. Dependency auditing (D2, D3)

`uv audit` (uv 0.14.0) **[V]**:

| Question | Answer |
|---|---|
| Stability | Preview. `--preview-features audit-command` silences the warning |
| Database | OSV `/v1/querybatch` (`--service-format osv` is the only option) |
| Data sent | Package name, version and ecosystem per locked package **[A]**. No source code, environment or credentials |
| Coverage | The whole universal lockfile, including dev dependencies and every Python-version variant (both `cffi` entries) |
| Exit status | `0` clean, `1` findings, `2` service or network error, re-confirmed in task 6.2 |
| Known defect | uv#22102 (silent exit 0) closed 2026-10-05, before 0.14.0 |
| Initial finding | `pygments 2.19.2`, PYSEC-2026-2987 / CVE-2026-4539, fixed by a targeted `uv lock --upgrade-package pygments` (D3) |

The audit step reports the outcome with a distinct annotation for each case. Every non-zero code fails the job.

```bash
rc=0
uv audit --locked --preview-features audit-command || rc=$?
case "$rc" in
  0) echo "No known vulnerabilities in uv.lock." ;;
  1) echo "::error title=Dependency audit::Known vulnerabilities in uv.lock. See the log above for packages, advisory IDs and fixed versions." ;;
  *) echo "::error title=Dependency audit::The audit could not complete (uv exit ${rc}): advisory service, network or execution error. This is not a vulnerability finding; re-run the job." ;;
esac
exit "$rc"
```

- There are no ignores, no `--ignore-until-fixed`, no `continue-on-error` and no automatic remediation.
- The audit is not part of `CI result` and not required: it is path-filtered on PRs, and OSV availability must not gate merges.
- Scheduled workflows run on the default branch only, and GitHub disables them after 60 days without repository activity.

**Maintainer runbook** (also in the README):

1. Read the annotation. For "could not complete", re-run, and check `osv.dev` and GitHub status if it persists.
2. Reproduce with `uv audit --locked`.
3. Run `uv tree --invert --package <pkg>` to see whether the package is runtime or dev.
4. Run `uv lock --upgrade-package <pkg>`, then the local gates, then open a PR.
5. Only if no fix exists and the advisory is inapplicable, add a single ID to `[tool.uv.audit] ignore` with a justification comment.

### 10. Dependabot (D7)

Checked against the Dependabot options reference **[V]**:

| Feature | `uv` | `github-actions` |
|---|---|---|
| `cooldown.default-days` | yes | yes |
| `cooldown.semver-*-days` | yes | no |
| `groups` with `applies-to` and `update-types` | yes | yes |
| `versioning-strategy` | yes | n/a |
| Cooldown on security updates | never | never |
| `open-pull-requests-limit` | version updates only; security PRs have a fixed limit of 10 | same |

Configuration:

- weekly on Monday at 09:00 `Asia/Kolkata`;
- `cooldown.default-days: 7`;
- one group per ecosystem for `minor` and `patch` version updates, with majors left ungrouped (separate PRs);
- limits of 3 (uv) and 2 (actions);
- `versioning-strategy: increase-if-necessary` for uv;
- commit prefixes `deps` and `ci`;
- no auto-merge, no extra permissions or secrets, and no labels configured.

Dependabot updates action SHAs together with their version comments.

**Limitation [V docs]:** Dependabot's uv support is documented at uv "v0.11", while the lockfile is written by 0.14.0. If Dependabot writes incompatible lock metadata, CI's `uv lock --check` (with uv 0.14.0) fails the PR, and the maintainer regenerates it locally. Observing this is a post-merge follow-up.

**Manual settings after merge** (not changed here): Dependency graph, Dependabot alerts and Dependabot security updates; later, `CI result` as a required check.

### 11. Tool requirements in tests (D5, D6)

A helper in `tests/helpers.py`:

- `env_flag(name) -> bool`: true when the variable is set to anything other than empty, `false` or `0` (case-insensitive). `ci_mode()` is `env_flag("CI")`.
- `require_tool(name, *, required_in_ci, required=False) -> str`:
  - returns the tool's path when it is found;
  - fails with a message naming the tool when it is missing and either `required` is true, or CI mode is on and `required_in_ci` is true;
  - otherwise calls `pytest.skip("<name> is not installed")`.

- `test_repo_docs.py`: `@pytest.mark.parametrize("shell", ["bash", "zsh"])`, so both cases are always collected. The shell's path is resolved at run time with `require_tool(shell, required_in_ci=shell == "bash" or sys.platform == "darwin", required=shell == "zsh" and env_flag("DEV_UTILS_REQUIRE_ZSH"))`. The README `rcd` function always runs through the real interpreter; only fzf is stubbed.
- `test_packaging.py`: the `uv` fixture uses `require_tool("uv", required_in_ci=True)`.
- Resulting behaviour:
  - **Ubuntu 3.14 CI job** (`DEV_UTILS_REQUIRE_ZSH=true`, zsh installed by the job): bash and zsh required.
  - **Ubuntu 3.15 CI job:** bash required; zsh runs if present, otherwise a visible skip.
  - **macOS (manual workflow, CI mode):** bash and zsh required.
  - **Local:** missing tools skip visibly unless `DEV_UTILS_REQUIRE_ZSH` is set.
- `CI=true` is set by GitHub Actions automatically. `DEV_UTILS_REQUIRE_ZSH` is the single explicit opt-in that a workflow sets for the job that must cover zsh.

### 12. Classifiers (D8)

| When | Classifiers | Expectation in `test_wheel_descriptive_metadata` |
|---|---|---|
| Baseline commit (after the local 3.14 gates pass) | `3`, `3 :: Only`, `3.14` | `== [3.14]` |
| After the hosted `Tests (ubuntu-24.04, Python 3.15)` job passes | `3.14`, `3.15` | `== [3.14, 3.15]` |

The tested-platform README line is updated at the same point. 3.13 is removed.

### 13. Permissions and security

- `permissions: contents: read` at workflow level in both workflows, with no job-level increases.
- `persist-credentials: false` on every checkout. Every external action is SHA-pinned.
- There is no `pull_request_target`, no secrets, no PATs, no artifact upload and no `curl | sh`.
- Only trusted contexts are interpolated: `matrix.*`, `runner.*`, step outputs passed via `env:`, `needs.*.result` via `env:`, `github.event_name`, and the PR number in `concurrency`.
- Fork and Dependabot PRs run with a read-only token and need nothing else.

### 14. Validation tooling

- actionlint is run with `go run github.com/rhysd/actionlint/cmd/actionlint@v1.7.12`: no global install, only Go's module and build caches.
- Dependabot configuration: `uvx check-jsonschema --builtin-schema vendor.dependabot .github/dependabot.yml`, run ephemerally.
- No YAML-grepping Python tests, and no OpenSpec or Node.js in CI (D9).

### 15. Cost and runtime [E]

| Measure | Value |
|---|---|
| Jobs per PR run | 5 (plus 1 audit job when dependency files change). The manual macOS workflow adds 1 job only when dispatched |
| Checkouts | 4 (plus 1 audit) |
| Parallelism | 4 jobs at once, then the aggregate |
| Wall clock, cold cache | About 4–6 min |
| Observed, PR #10 first run (cold cache, Ubuntu) | Quality 12 s, Tests 36–38 s, Packaging 19 s, audit 9 s per job; the Ubuntu default suite itself ran in about 19 s |
| Billing | The repository is public **[V]**, so standard runners, macOS included, are free. The constraint is macOS arm64 capacity, not cost |

Cache effectiveness and timings are observed during normal runs, not benchmarked with extra reruns.

## Alternatives considered

| Alternative | Why not |
|---|---|
| Keep 3.13 as the minimum and test 3.13–3.15 | Superseded by D1 |
| Required macOS job in CI | Removed after real runner-capacity failures on PR #10. It is now optional and manually dispatched |
| No zsh on Linux and rely on macOS for zsh | Superseded: macOS is no longer required, so the Ubuntu 3.14 job installs zsh to keep native zsh coverage on every PR |
| uv without checksum enforcement, or downgrade to a bundled version (0.13.12) | Declined (D4). Explicit pinned checksums keep 0.14.0 |
| Fetch checksums at run time | Same trust root as the artefact, and explicitly disallowed |
| `uv run --no-sync` | Could run against a stale environment. `UV_LOCKED` is safer |
| `pip-audit` | Needs an exported or installed environment, and duplicates `uv audit` |
| Audit inside `ci.yml` | Would make CI non-deterministic or force scheduled matrix runs |
| Require each job in branch protection | Brittle matrix names. The aggregate check is stable |
| Separate workflow per check, nox, tox, Makefile | Unnecessary at this size, and excluded by the constraints |

## Risks / Trade-offs

- **`uv audit` is preview.** → uv is pinned, exit codes are re-checked on uv bumps, and any non-zero code fails.
- **OSV outage turns the audit red.** → The annotation says to re-run. The audit is not part of `CI result`.
- **Scheduled audit disabled after 60 days of inactivity.** → Documented. Re-enable from the Actions tab.
- **Pinned checksums must be updated manually with uv.** → Documented in design and README. A mismatch fails closed.
- **Dependabot's uv is older than 0.14.0.** → `uv lock --check` catches it.
- **macOS is not verified on every PR.** → It is verified locally on Apple Silicon, and the manual `macOS compatibility` workflow is available. Linux bash and zsh coverage runs on every PR.
- **The zsh install uses apt at run time** (network, a few seconds). → It runs only when zsh is missing, in one job, and installs no other package. Failure to install fails the job.
- **Python 3.15 installs `cffi` 2.1.1, while 3.14 installs 2.0.0.** → That is the reason for testing 3.15. `fail-fast: false` isolates it.
- **Dropping 3.13 is breaking for users on 3.13.** → Intentional (D1). The resolver rejects 3.13 cleanly via `Requires-Python`.
- **Runner image updates.** → Explicit labels, and logged versions and architecture.
- **No branch protection yet.** → The owner enables `CI result` after merge.

## Migration Plan

1. Commit the OpenSpec artefacts.
2. Commit the Python 3.14 baseline.
3. Commit the pygments remediation.
4. Commit the test tool policy.
5. Commit the CI workflow.
6. Commit the audit workflow.
7. Commit Dependabot.
8. Commit the documentation.
9. Push `ci/quality-gates` for review (no PR yet).
10. After PR #10's macOS capacity failure: commit the revised artefacts, the explicit zsh request in tests, the Ubuntu-only CI with zsh, `macos.yml`, and the documentation.

After the hosted 3.15 job passes, add the 3.15 classifier and update the documentation in a separate commit.

**Rollback:** delete or disable the workflows. Reverting the 3.14 baseline is a single commit revert plus a re-lock.

## Approved decisions

D1 (revised after PR #10): minimum Python 3.14; required matrix Ubuntu 24.04 x86_64 with 3.14 and 3.15; macOS 26 arm64 with 3.14 is a manual-dispatch workflow outside `CI result`.
D2: separate audit, excluded from `CI result`.
D3: targeted pygments fix.
D4 (modified): uv 0.14.0 with mandatory pinned checksums.
D5 (modified): required tools fail in CI; optional or local missing tools skip visibly.
D6 (revised after PR #10): the Ubuntu 3.14 job installs zsh if it is missing and requires bash and zsh; the Ubuntu 3.15 job requires bash, with zsh optional; macOS requires both; locally, missing tools skip visibly.
D7: Dependabot policy.
D8 (modified): 3.14 classifier after local verification, 3.15 after hosted verification, no 3.13.
D9 declined.
D10: `UV_LOCKED=1`.
D11 declined.
