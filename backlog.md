# Dev Utils backlog

## MyRig — a personal developer platform

**Status** Proposed. MyRig is the working name. All commands beginning with
`myrig` and all tap instructions below describe the intended experience.

**Goal** Install one command on a fresh machine, use it to inspect all my
projects, and apply my preferred GitHub policy after reviewing the changes.
Someone else should be able to use the same tool with their own account and
policy. Keep it local, opinionated and usable without a hosted service.

**First release** Unify the three existing entry points and distribute the
result through Homebrew. Keep the repository at `codespider/dev-utils` and
the Python distribution named `dev-utils`. The executable and formula can
both be called `myrig`. Confirm the name before publishing.

### Target experience

A new user installing the first release should be able to run:

```sh
brew install codespider/tap/myrig
myrig --version
myrig doctor
myrig repo --root ~/code status
```

For GitHub settings, sign in with `gh auth login` if needed. Start with a
read-only review. The example scopes the first write to one repository.

```sh
myrig settings audit --all
myrig settings plan OWNER/REPO
myrig settings apply OWNER/REPO
myrig settings audit OWNER/REPO
```

Replace `OWNER/REPO` with a repository you administer. Run the workflow that
reports `CI result` before enforcing the bundled policy. Requiring a check
that never runs can block every PR. Installing, upgrading or diagnosing
MyRig must never apply settings.

### 1. Unify the CLI in dev-utils

**Proposed OpenSpec change** `unify-developer-cli`

[pyproject.toml](pyproject.toml) already packages three Click commands.
Add one root group and register the existing command objects under it.
Keep one implementation of each operation. Avoid shelling out to the old
executables or duplicating option definitions.

| Current entry point | Preferred invocation | Behaviour to preserve |
| --- | --- | --- |
| `repo ls` | `myrig repo ls` | Checkout discovery and sorted output |
| `repo status` | `myrig repo status` | Local inspection, root and layout selection |
| `repo clone URL` | `myrig repo clone URL` | Existing destination and URL handling |
| `repo pull` | `myrig repo pull` | Existing fast-forward and skip safeguards |
| `repo settings audit` | `myrig settings audit` | Read-only compliance check and drift exit code |
| `repo settings plan` | `myrig settings plan` | Read-only preview of managed differences |
| `repo settings apply` | `myrig settings apply` | Confirmation, pre-write checks and verification |
| `git-branch-cleanup` | `myrig git cleanup` | Preview by default and existing deletion safeguards |
| `jwt-decode` | `myrig jwt decode` | Standard input, inspection and optional JWKS verification |

- [ ] Add the `myrig` script and include its module in the wheel. Read the
      version from installed `dev-utils` metadata.
- [ ] Keep `repo` for local checkout operations. Register the existing settings
      group directly under `myrig` for remote policy management. If nesting
      the existing repo group also exposes `myrig repo settings`, keep it as
      an alias and document one preferred spelling.
- [ ] Preserve `REPO_HOME`, `--root`, `--layout`, stdin, stdout, stderr, JSON,
      exit codes and non-interactive behaviour. Check nested Click contexts,
      help text and error hints for hard-coded legacy program names.
- [ ] Keep all three original Python entry points working. Preserve invocation
      through `git branch-cleanup` where the old executable is installed.
      Do not add deprecation noise to machine-readable output.
- [ ] Add `myrig doctor` as a read-only diagnostic. Report the CLI version,
      Git and GitHub CLI availability, the selected repository root and
      whether the packaged policy loads. Explain which commands need each
      missing tool. Keep authentication checks explicit and redact secrets.
      Local commands and help must work offline without GitHub credentials.
- [ ] Update the README, command guides and installed-wheel tests. Include an
      old-to-new command table and one safe first session.

#### Preserve the existing policy contract

Keep [default.toml](src/repo_organizer/settings/default.toml) as the single
source of defaults. The formula must package the same file as the wheel.
Do not read an implicit policy from the current checkout.

| Mode | Expected scope |
| --- | --- |
| No config | Packaged repository preferences, default-branch protection and security controls |
| `--baseline-only` | Only delete merged head branches automatically |
| `--config FILE` | Explicit TOML policy with the existing baseline and override semantics |

The bundled preferences include squash-only merges, disabled Wiki and
Projects, and branch updates. Preserve automatic capability handling for
public and private repositories. Show unsupported or unverifiable controls
accurately. Keep `--baseline-only` and `--config` mutually exclusive.

Retain multi-repository selection, exclusions, fork handling and the
authenticated-owner default for `--all`. Keep the existing identity and
permission checks, fatal-error handling and bounded verification reads.
Never retry a write merely because a subsequent read is stale.

See [repository settings](docs/repo-settings.md) and the separate
[settings roadmap](docs/backlog/repo-settings-roadmap.md) for policy work.

#### Acceptance tests

- [ ] Compare old and new invocations against the same temporary Git fixtures
      and scripted `gh` responses. Cover success, invalid input, permission
      denial, partial failure and interruption.
- [ ] Confirm audit returns 3 on drift, plan returns 0 on the same drift, and
      apply returns 1 when convergence cannot be verified. Confirm no writes
      from audit, plan or doctor. A second successful apply sends only reads.
- [ ] Exercise branch cleanup preview and JWT input through a pipe. Verify
      inspection output remains distinguishable from verified claims.
- [ ] Install the wheel outside the checkout and smoke-test all four scripts,
      policy loading, help and version output. Run the existing default and
      packaging suites plus lint, formatting and type checks.

### 2. Ship one Homebrew formula

**Proposed OpenSpec change** `distribute-myrig-with-homebrew`. Start after
the command contract is stable and a tagged source archive is available.

Create a public `codespider/homebrew-tap` repository with
`Formula/myrig.rb`, a short README and a formula test workflow. Keep all
application code and release notes in `dev-utils`. Start with one formula
and a source installation. Defer bottles until build times justify them.

| Component | Distribution decision |
| --- | --- |
| Python | Depend on a supported brewed interpreter, initially Python 3.14 |
| Click and PyJWT with crypto support | Install pinned runtime resources and transitive dependencies in a private virtual environment |
| Git and GitHub CLI | Declare runtime dependencies for the supported workflows |
| GitHub authentication | Reuse the user's existing gh session. Never bundle or persist tokens |
| uv, just, Copier and scanners | Keep out of the core install. Document project-specific prerequisites separately |

- [ ] Use a versioned release archive and SHA-256. Pin and verify Python
      resources for both target platforms. Check native build requirements
      for cryptography on clean runners. Exclude test and lint dependencies.
- [ ] Expose only `myrig` in Homebrew's bin directory. Inspect the installed
      links explicitly because installing the Python distribution creates
      the legacy scripts too. Avoid collisions with Android's `repo`.
- [ ] Retain `uv tool install` as the alternative for existing users and
      scripts that need the old executable names. Document how to inspect
      `type -a myrig` before switching installation methods. Never uninstall
      another package or edit shell startup files automatically.
- [ ] Test installation on Apple Silicon macOS and Linux x86-64. Run
      `brew style`, `brew audit`, an actual install and `brew test`. Exercise
      help, version, a temporary Git checkout and a synthetic JWT. Verify
      the installed policy loads without a source checkout or live account.
- [ ] Confirm uninstall removes only formula-owned links and files. Preserve
      repositories, personal TOML files, gh authentication and other tools.

### 3. Release and upgrade workflow

Start with a manually reviewed formula PR for the first release. Automate
these same steps once a clean installation works on both platforms.

1. [ ] Pick the next unused dev-utils version. Align Python metadata,
       changelog and tag. Keep versions independent of shared CI releases.
2. [ ] Run CI on the exact release commit. Build and test the wheel and
       source distribution. Publish the tagged release and record its digest.
3. [ ] Generate a tap PR updating the version, URL, checksum and any changed
       runtime resources. Use narrowly scoped cross-repository credentials
       only in the trusted release job. Never expose them to PR test jobs.
4. [ ] Require tap CI to pass before merging. Confirm `myrig --version` agrees
       with the tag and the installed default policy matches the release.
5. [ ] From the second release onward, test `brew upgrade myrig` from the
       previous version. Verify existing user config and legacy uv installs
       remain intact. Call out policy changes in release notes, especially
       for unattended `apply --yes --all` users.
6. [ ] Document recovery. A failed tap update leaves the previous formula
       available. Fix a bad published release with a new patch version and
       retest the upgrade. Never move a published tag.

### 4. Later — connect the personal developer workflow

Only pick these up after the CLI and install path have proved useful.

- [ ] **Create a project.** Explore `myrig new python my-service` using a
      tagged Copier template from `codespider/project-templates`. Preserve
      Copier answers for updates. Refuse to overwrite an existing destination.
- [ ] **Bootstrap GitHub.** Make remote creation explicit. Show owner and
      visibility before creating anything. Push the initial workflow, verify
      `CI result` runs, then offer a separate settings plan and apply.
- [ ] **Reuse CI.** Keep reusable workflows in `codespider/.github` and
      project-specific checks in each justfile. Let users keep running
      `just ci-checks` directly. Avoid a second CI implementation in Python.
- [ ] **Document one end-to-end guide.** Cover a new project, adoption of
      an existing repository and auditing a whole account. Include recovery
      when a private repository lacks a protection or security capability.

**Out of scope for the first release** A dashboard, hosted account, state
database, plugin system, infrastructure provisioning, automatic repository
creation and changes to live GitHub settings during installation or tests.

**Done for the first release** A developer can install MyRig with one brew
command, inspect local projects, review GitHub policy drift, deliberately
apply a change to one selected repository and verify the result. Existing
Python-tool installations continue to support their original commands.
