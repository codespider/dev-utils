# dev-utils

[![CI](https://github.com/codespider/dev-utils/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/codespider/dev-utils/actions/workflows/ci.yml?query=branch%3Amain)

Developer Utility scripts and tools

## JWT decoder (CLI)
Inspect JWTs from the terminal, and optionally verify them against a JWKS.

- Install with pipx (from Git):
  ```bash
  pipx install --python "$(uv python find 3.14)" "git+https://github.com/codespider/dev-utils.git@main"
  ```

**Inspection (default).** `jwt-decode` decodes and prints the header and
payload without checking the signature, expiry, audience or issuer, and
without any network access. Expired and unsigned tokens are shown. Every
successful inspection ends with this line on standard error:

```text
WARNING: Signature not verified. Do not trust these claims.
```

**Verification (`--verify --jwks URL`).** The token is accepted only if its
signature verifies with a key from the JWKS at the HTTPS URL you give, and
its `exp`, `nbf` and `iat` (when present), `aud` and `iss` claims pass. Only
then is it printed, without the warning. Any failure prints an error and
never falls back to inspection.

| | Inspection | Verification |
|---|---|---|
| Network | Never | One HTTPS request to `--jwks` |
| Signature, `exp`/`nbf`/`iat` | Not checked | Checked |
| `aud`, `iss` | Not checked | Checked against `--aud` and `--iss` |
| Unsigned or expired tokens | Shown | Rejected |
| Standard output | Header and payload | Same rendering |
| Standard error on success | The warning line | Empty |
| `--jwks`, `--aud`, `--iss` | Not allowed (usage error) | Allowed |

- Usage (the JWKS URL, audience and issuer are example values):
  ```bash
  # Inspect, reading the token from standard input or a file
  printf '%s' "$TOKEN" | jwt-decode
  jwt-decode --file token.jwt
  jwt-decode --raw --file token.jwt        # raw epoch values, no ISO times

  # Verify against a JWKS
  printf '%s' "$TOKEN" | jwt-decode --verify \
    --jwks https://idp.example.invalid/.well-known/jwks.json \
    --aud my-api \
    --iss https://idp.example.invalid/
  ```

Pretty timestamps are shown by default; `--raw` prints raw epoch values.
`--iss` may be repeated: the token's `iss` must equal one value exactly.
`--verify` and `--no-verify` cannot be combined; `--no-verify` is the
default. Empty `--jwks`, `--aud` and `--iss` values are rejected.

**Key requirements.** The token's `alg` must be RS256, RS384, RS512, ES256,
ES384, ES512, PS256, PS384 or PS512 (`none`, HMAC and EdDSA are refused), and
its header must have a `kid`. Both are checked before anything is fetched.
`jku`, `x5u`, `jwk` and `x5c` header values are never used. The JWKS must
contain exactly one signing key with that `kid`:

- `use`, when present, must be `sig`; `key_ops`, when present, must be a list
  of distinct strings that includes `verify` and nothing other than `sign`
  and `verify`. Keys with other usages are ignored; malformed,
  contradictory or mixed-purpose values (for example `verify` with
  `encrypt`) are rejected. Keys without these fields are accepted.
- A key's `alg`, when present, must equal the token's `alg`, and its key
  type must fit the algorithm. RSA keys must be at least 2048 bits.
- Other keys in the set, including malformed ones, are ignored.

**Network limits.** JWKS retrieval is deliberately strict:

- HTTPS only, with certificate and host-name verification. `--jwks` must be
  an absolute `https://` URL with a host and no user name, password or
  fragment; anything else is rejected before any input is read.
- Redirects are never followed. If your identity provider redirects, use the
  final URL (`curl -sI https://idp.example.invalid/.well-known/jwks.json`
  shows it).
- Exactly one request, with no retries.
- Each blocking network operation (connect, TLS handshake, each read) times
  out after 5 seconds.
- A 15-second response deadline is checked once the response headers have
  arrived and before every read of the body. It is not an end-to-end limit:
  DNS resolution, slowly sent response headers, and the read in progress
  when the deadline passes are not interrupted by it.
- Responses larger than 1 MiB are rejected.
- `HTTPS_PROXY` and `NO_PROXY` are honoured (on macOS, the system proxy
  settings are used when no proxy environment variable is set). The connection is tunnelled
  through the proxy and TLS is still verified against the `--jwks` host.

**Security limitations.**

- Inspection establishes nothing: not authenticity, validity or
  authorisation.
- Verification establishes the signature and the claims you configured,
  nothing more. It does not mean the token is appropriate for any particular
  application. `aud` and `iss` are required only when you pass `--aud` and
  `--iss`, and `exp` is never required (it is checked when present).
- The tool is meant for trusted JWKS endpoints that you choose. It is not a
  service for fetching URLs on behalf of others.
- A token passed as an argument can end up in your shell history and is
  visible to other local users in process listings. Prefer standard input or
  `--file` for real credentials.
- Token input size is not limited (a future consideration).

**Errors.** A failure prints one `Error: …` line with a fixed message. The
tool never echoes the token, claim values, option values, the `--jwks` URL,
JWKS response content, key material or library error text. Usage errors
name the option but not unexpected extra arguments, unknown option names or
the `--file` path. To diagnose a
problem, set `JWT_DECODE_DEBUG=1` to show the underlying traceback. Debug
output may contain sensitive data (tokens, URLs and query strings, response
fragments), so do not share it unredacted.

**Exit status.**

| Status | Meaning |
|---|---|
| 0 | Token decoded (and verified, with `--verify`) |
| 1 | Malformed token, unreadable input, rejected `--jwks` URL, JWKS retrieval failure, failed verification, or an unexpected internal error |
| 2 | Usage error: no token input, `--file` cannot be opened, `--verify` without `--jwks`, `--verify` with `--no-verify`, `--jwks`/`--aud`/`--iss` without `--verify`, or an empty option value |

**Changes in this version.**

- Inspection prints the warning line above on standard error. Standard
  output is unchanged.
- `--jwks`, `--aud` and `--iss` without `--verify` are usage errors instead
  of being silently ignored.
- `--verify` and `--no-verify` together are a usage error.
- `--jwks` must be an `https://` URL; `http`, `file` and similar URLs are
  rejected.
- Redirects from the JWKS endpoint are no longer followed.
- Stricter key selection: duplicate signing `kid`s, mismatched `alg`,
  invalid or mixed-purpose `use`/`key_ops` and RSA keys under 2048 bits are
  rejected, and tokens without a `kid` fail before any request.
- Usage errors no longer echo unexpected extra arguments, unknown option
  names or `--file` paths.
- Tokens whose header has unknown critical parameters (`crit`) or a
  non-string `kid` are rejected as `Error: Invalid token`, even for
  inspection (PyJWT 2.15 behaviour).

## Git branch cleanup (CLI)
`git-branch-cleanup` finds local branches whose remote branch was deleted after
being merged, explains every decision, and deletes only what it can prove is
safe. It is deliberately not called `git-clean` (Git's `git clean` deletes
untracked files).

- Install from a checkout (installs all three commands: `jwt-decode`,
  `git-branch-cleanup` and `repo`):
  ```bash
  uv tool install .
  # or
  pipx install .
  ```

- Usage (run anywhere inside a working tree; one repository per run):
  ```bash
  git-branch-cleanup                     # read-only preview (same as --dry-run)
  git-branch-cleanup --refresh           # fetch + prune the remote's tracking refs, then preview
  git-branch-cleanup --apply             # refresh, confirm, then delete with `git branch -d`
  git-branch-cleanup --remote upstream   # required when there are several remotes
  git-branch-cleanup --base origin/release
  git-branch-cleanup --protect 'release/*' --protect hotfix
  ```

**Preview is read-only.** Without `--refresh`/`--apply` nothing is fetched,
pruned, deleted or reconfigured, and the remote is not contacted. Upstream
status then comes from your local remote-tracking refs, so matching branches
are shown as *potential* candidates, "not verified against remote".

**Eligibility.** A branch is deleted only if all of these hold:
1. it tracks a branch on the selected remote (`branch.<name>.remote`/`merge`);
2. that remote branch is absent after a successful refresh in the same run;
3. its tip is an ancestor of the base, and of the current `HEAD` (otherwise
   `git branch -d` would refuse; update your current branch first);
4. it is not protected and its state is unambiguous.

**Protected branches** (never candidates): the current branch; branches checked
out, rebased or bisected in any worktree; the remote's default branch and
`init.defaultBranch`; the base branch; `main`, `master`, `develop`,
`development`; and branches matching `--protect PATTERN` or the multi-valued Git
config `branch-cleanup.protect` (e.g. `git config --add branch-cleanup.protect
'release/*'`). All sources are combined; none can un-protect a branch.
Patterns use shell-style matching on the full branch name: `*` matches any
characters including `/`, `?` one character, `[...]` a set; matching is
case-sensitive. The tool only reads Git configuration; it never writes it.

**Upstream gone ≠ merged.** A deleted remote branch only says someone removed
it. The branch must also be merged by ancestry. Branches merged by **squash or
rebase** have different commits, so they are always kept ("Contains unmerged
commits"); delete those yourself after checking.

**Base.** By default the base is the remote's default branch. The preview uses
your local `<remote>/HEAD` (unverified). `--refresh`/`--apply` ask the remote
directly; if your local `<remote>/HEAD` is outdated or missing on the remote,
deletion is disabled until you run `git remote set-head <remote> --auto` or pass
`--base`. Main/master are never guessed.

**Remotes.** Only the selected remote is considered. With several remotes,
`--remote` is required. Branches tracking another remote are skipped. A refresh
fetches only that remote, with its configured refspecs, never touches tags, and
is refused for mirror remotes or refspecs that write outside
`refs/remotes/<remote>/`.

**Apply and confirmation.** `--apply` refreshes (and stops if that fails),
prints the exact branches and commits to delete, and asks `Delete N
branch(es)? [y/N]`. Only `y`/`yes` proceeds; Enter or `n` declines (exit 0)
and end of input (Ctrl-D) aborts (exit 1). If standard input is not a
terminal, nothing is deleted. Immediately before each deletion the tool re-reads
the branch tip, `HEAD`, base, upstream configuration, worktrees and protections;
anything that changed since confirmation causes that branch to be skipped.
Deletion uses `git branch -d` only: no force option, no remote or tag deletion.
Each deleted branch is reported with its old commit, so it can be restored with
`git branch <name> <commit>`.

The re-check and the deletion are separate steps, so this is not atomic: if
another process changes the branch in the few milliseconds between them, Git's
own `-d` check (merged into `HEAD`, not checked out) is the only safeguard
left. Avoid running it while other tools are rewriting branches.

**Exit status.**

| Status | Meaning |
|---|---|
| 0 | Preview/refresh done, nothing to delete, all confirmed branches deleted, or you declined |
| 1 | Error, refused or failed refresh, deletion disabled under `--apply`, non-interactive `--apply` or aborted prompt, or any branch skipped or refused during deletion |
| 2 | Usage error (bad options, unknown remote, several remotes without `--remote`, invalid `--base`) |
| 130 | Interrupted during deletion (a partial summary is printed) |

## Repository organizer: `repo` (CLI)
`repo` keeps local Git checkouts under one root directory navigable: list them
for shell navigation, clone new ones to a predictable place, see their state at
a glance, and fast-forward the ones that can be updated safely. It never moves,
deletes or reorganises existing checkouts.

- Install from a checkout (the same install provides `jwt-decode`,
  `git-branch-cleanup` and `repo`):
  ```bash
  uv tool install --force .     # or: pipx install --force .
  type -a repo                  # check which `repo` your shell will run
  ```
  Google's Android **Repo** tool also installs a command called `repo`
  (Homebrew `repo`, Debian/Ubuntu package `repo`, or `~/bin/repo`). If both are
  installed, whichever comes first on `PATH` wins silently; `type -a repo`
  lists them in order.

- Usage (global options come **before** the subcommand):
  ```bash
  repo                          # same as `repo ls`
  repo ls                       # one absolute path per line, sorted
  repo ls --null | xargs -0 -n1 echo
  repo status                   # offline overview
  repo clone git@github.com:codespider/dev-utils.git
  repo pull --dry-run           # what would be updated (no network)
  repo pull                     # fast-forward eligible repositories
  repo --root ~/src --layout hierarchical ls
  ```

**Root.** `--root DIR`, else `$REPO_HOME` (if set and non-empty), else `~/code`.
Read on every run; `~` and relative paths are expanded. The root must already
exist and must not itself be a repository; no command ever creates it.

**Layouts.** Discovery finds both, without moving anything:

| Layout | Checkout path | Discovered at depth |
|---|---|---|
| flat | `<root>/<repo>` | 1 |
| hierarchical | `<root>/<host>/<namespace>/<repo>` (1–3 namespace segments, e.g. GitLab subgroups) | 3–5 |

`--layout auto` (default) lists both; `flat`/`hierarchical` restrict the
listing. Discovery looks at most 5 levels deep (`MAX_DEPTH`), recognises
ordinary clones and linked worktrees (`.git` directory or file), skips bare
repositories, hidden and dependency directories (`node_modules`, virtual
environments, …), never descends into a repository and never follows
symlinked directories. It runs no Git command, so `repo ls` is fast and works
without Git. Unreadable directories are reported on stderr and skipped.

**`repo ls`.** Absolute paths only, no colours or headers; diagnostics go to
stderr. An empty root prints nothing and exits 0. Paths containing a newline
are omitted unless you use `--null`.

**`repo status`.** Read-only and offline (nothing is fetched):

```text
Repository      Branch       State      Tracking
-------------------------------------------------------
dev-utils       main         clean      up-to-date
experiment-deck master       clean      no upstream
inference-lab   feature/ui   modified   ahead 2

Summary: 3 repositories, 2 clean, 1 not clean, 0 errors
Tracking reflects each repository's remote-tracking refs as of its last fetch; nothing was fetched.
```

State is one of `clean`, `untracked`, `modified`, `conflicted`, or an operation
in progress (`merging`, `rebasing`, `applying`, `cherry-picking`, `reverting`,
`bisecting`). Tracking is `up-to-date`, `ahead N`, `behind N`, `ahead N, behind
M`, `no upstream`, `upstream gone`, `detached` or `no commits`. Ahead/behind
reflect your last fetch.

**`repo clone <url>`.** Accepts `https://host/namespace/name[.git]`,
`ssh://[user@]host[:port]/namespace/name[.git]` and `[user@]host:namespace/name[.git]`.
By default (`auto` and `flat`) it clones to `<root>/<name>`, matching existing
flat checkouts; `--layout hierarchical` clones to `<root>/<host>/<namespace>/<name>`
(namespace required, at most 3 segments). It prints only the new path, so
`cd "$(repo clone <url>)"` works.
- Rejected before anything is touched: `http://`, `git://`, `file://` and other
  schemes, URLs with an embedded password (use a Git credential helper or SSH),
  query strings, `..`/`.`/empty segments, segments starting with `-` or `~`.
- It never overwrites: if the destination exists (even as an empty directory),
  it fails and, for a flat destination, suggests `--layout hierarchical`. It
  never switches layout by itself.
- The destination is reserved atomically, the clone happens in a hidden
  `.repo-clone-*` directory next to it and is then renamed into place, so a
  failed, timed-out or interrupted clone leaves nothing behind except
  directories that existed before. One residual case remains: if another
  process deletes the reserved empty directory mid-clone and creates its own
  empty directory there, that empty directory would be replaced.
- Authentication is Git's own (SSH agent, credential helpers); `repo` stores
  no credentials and initialises no submodules.

**`repo pull` — safe bulk updates.** Repositories are processed one at a time.
A repository is updated only if **all** of these hold: HEAD is attached and the
working tree is clean, including untracked files; no merge, rebase,
cherry-pick, revert or bisect is in progress; the current branch has the same
name as the remote's default branch (your cached `<remote>/HEAD`) and tracks
exactly `<remote>/<default>` (any remote name, any default branch name); the
remote is not a mirror and its fetch refspec maps branches to
`refs/remotes/<remote>/`. Then:
1. the remote is asked for its current default branch (`git ls-remote
   --symref`); if it differs from the cached `<remote>/HEAD`, the repository is
   skipped with the remedy `git remote set-head <remote> --auto` (never run
   automatically);
2. only that one branch is fetched into `refs/remotes/<remote>/<default>` — no
   tags, no pruning, no submodules, and no other configured refspecs;
3. the repository is re-checked (branch, commit, upstream, remote URL, clean);
4. it is fast-forwarded with `git merge --ff-only --no-overwrite-ignore`, so a
   locally ignored file is never overwritten by an incoming tracked file.

It never rebases, creates merge commits, switches or deletes branches, stashes,
resets, cleans, pushes, updates submodules or writes Git configuration.
**Repository hooks run as with plain Git** (e.g. `post-merge`), so only run
`repo pull` on repositories you trust.

```text
UPDATED     dev-utils             0f4c…9a1e..7b2d…c3f0 (2 commits)
UNCHANGED   awesome-python-talks  up to date
SKIPPED     inference-lab         dirty working tree (uncommitted changes)
SKIPPED     experiment-deck       no upstream configured for 'master'
FAILED      horizon-radar         diverged from origin/main: ahead 1, behind 3

Summary: 1 updated, 1 unchanged, 2 skipped, 1 failed
```

Updated lines show the full 40-character original and new commit IDs
(shortened with `…` above). To undo an update,
use the **original** ID from the report (not `HEAD@{1}`, which later Git
commands move): `git -C <repo> reset --keep <original-id>`. Nothing is rolled
back automatically. A local branch that is only ahead is `UNCHANGED`;
diverged history, a repository that changed during the update, or a Git error
(network, authentication, timeout) is `FAILED` and the batch continues.
`repo pull --dry-run` performs only the local checks (labels `ELIGIBLE`,
`SKIPPED`, `FAILED`), contacts no remote and changes nothing; whether a
fast-forward is possible is only known after fetching.

On Ctrl-C the current repository is reported `INTERRUPTED`, remaining ones are
not started, and the summary says how many were not processed; check the
interrupted repository with `git status`.

**Exit status.**

| Status | Meaning |
|---|---|
| 0 | Success, including policy-based skips and dry runs |
| 1 | A repository operation failed (`FAILED` lines, `status` error rows, clone failure, destination exists, Git missing or older than 2.36) |
| 2 | Invalid usage or configuration (bad option or layout, missing/unreadable root, root is a repository, rejected clone URL) |
| 130 | Interrupted |

**Shell navigation (`rcd`, optional).** `repo` cannot change your shell's
directory, so paste this function into your own `~/.zshrc` or `~/.bashrc`
(nothing is installed for you). It needs [fzf](https://github.com/junegunn/fzf);
without fzf it just tells you so.

<!-- rcd:begin -->
```sh
rcd() {
  if ! command -v fzf >/dev/null 2>&1; then
    printf 'rcd: fzf is required (https://github.com/junegunn/fzf)\n' >&2
    return 1
  fi
  local list dir
  list=$(repo ls) || return
  if [ -z "$list" ]; then
    printf 'rcd: no repositories found\n' >&2
    return 1
  fi
  dir=$(printf '%s\n' "$list" | fzf --height 40% --reverse --query "$*") || return 0
  [ -n "$dir" ] && cd -- "$dir"
}
```
<!-- rcd:end -->

`rcd` opens the picker; `rcd infer` pre-fills the query. Cancelling leaves you
where you were; paths with spaces work.

**Migrating from `scripts`.** `repo` replaces the 2019 repository organizer
from [codespider/scripts](https://github.com/codespider/scripts) (last commit
`4c51609`), which cloned repositories into `<host>/<owner>/<repo>` folders and
provided `repo ls`, `repo clone`, `repo pull` and an `rcd` alias. This is an
independent reimplementation (MIT, like the rest of dev-utils) that used the
original only as a behavioural reference; no code was copied. To migrate:
1. `ls -l /usr/local/bin/repo` — remove that link only if it points to
   `scripts/main.py`;
2. replace any `alias rcd=…` line in your shell configuration with the function
   above;
3. install dev-utils as shown at the top of this section. `REPO_HOME` keeps
   working; the old `repo1` command and the `parse` dependency are gone.

| Old behaviour | Now |
|---|---|
| Listed only `<root>/*/*/*`; the `~/code` fallback was never expanded | Flat and hierarchical checkouts, sorted, `~` expanded |
| Any entry ending in `.git` counted as a repository | Only real working trees (`.git` dir/file, linked worktrees) |
| `clone` and `pull` crashed on argument handling | Both work and are tested through the real entry point |
| `clone` ran shell commands, ignored failures, cloned into `<host>/<owner>/<repo>` | No shell, validated URLs, never overwrites, flat by default, `--layout hierarchical` for the old structure |
| `pull` required `master` as the only branch, missed untracked files, ran a plain `git pull`, stopped on the first error | Any default branch, untracked files count as dirty, verified fast-forward only, skip reasons, batch continues, non-zero exit on failure |
| No status overview | `repo status` |
| `make install` linked into `/usr/local/bin` and edited `~/.zshrc` | `uv tool install` / `pipx install`; shell function is opt-in |

## Development

Requires Python 3.14 or newer and [uv](https://docs.astral.sh/uv/).
`pyproject.toml` and `uv.lock` are the only dependency definitions.

- **Runtime dependencies** (installed with the package): `click` and
  `pyjwt[crypto]`.
- **Development dependencies** (the `dev` group; installed by `uv sync`, never
  shipped with the package): pytest, Ruff and mypy.

Set up the environment:

```bash
uv sync --locked
```

Quality checks. These run **offline** once the environment is synced:

```bash
uv lock --check
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run pytest -q
```

To apply formatting locally:

```bash
uv run ruff format .
```

Packaging verification and building:

```bash
uv run pytest -m packaging   # build, inspect and install the wheel and sdist in temporary environments
uv build                     # write the sdist and wheel to dist/
```

**Network access.** `uv sync --locked`, `uv lock`, `uv build` and
`uv run pytest -m packaging` may need to download dependencies, unless uv's
cache already has them. The default tests use only temporary directories,
local Git repositories and simulated JWKS responses. They never read or change
your Git configuration, your repositories or your installed tools. Packaging
tests are opt-in because they build the package and install it into temporary
virtual environments.

### Continuous integration

The [CI workflow](.github/workflows/ci.yml) runs the commands above on every
pull request to `main` and every push to `main`:

- **Quality:** `uv lock --check`, `uv sync --locked`, Ruff lint, Ruff format
  check and mypy.
- **Tests:** `uv run pytest -q -rs` with uv offline, on Ubuntu 24.04 (x86_64)
  with Python 3.14 and 3.15. The Python 3.14 job also installs zsh, so the
  README shell function runs under both bash and zsh.
- **Packaging:** `uv run pytest -m packaging -rs` and `uv build`.
- **CI result:** passes only when all of the above passed.

macOS is not part of required CI, because hosted macOS arm64 runners can wait
a long time for capacity. The [macOS compatibility
workflow](.github/workflows/macos.yml) runs the same test suite on macOS 26
(arm64) with Python 3.14. It runs only when started by hand from the Actions
tab, and its result does not affect `CI result`.

The locked environment (`uv sync --locked`) is what the quality checks and
tests run in. The packaging tests additionally install the built wheel into
fresh virtual environments, resolving `click` and `pyjwt[crypto]` from the
package index using the declared constraints. Offline application behaviour
is enforced by the test suite itself, not by uv's offline mode.

Tests that need an external tool are always collected. If the tool is
missing, they are skipped with a reason, which `-rs` shows. When the `CI`
environment variable is set (and is not `false` or `0`), a missing required
tool fails instead: `uv` and `bash` everywhere, and `zsh` on macOS. Setting
`DEV_UTILS_REQUIRE_ZSH=true` makes a missing `zsh` fail on any platform; the
Python 3.14 CI job sets it.

**Tested platforms.**

- Linux: Ubuntu 24.04 (x86_64) with Python 3.14 and 3.15, on every pull
  request and push to `main`.
- macOS: Apple Silicon with Python 3.14, verified locally. The manual macOS
  compatibility workflow can repeat this on a hosted runner.
- Windows is not tested.

### Dependency auditing

```bash
uv audit --locked   # needs network access
```

The audit checks every locked package, including runtime, development and
platform-specific dependencies, against the [OSV](https://osv.dev) advisory
database. Only package names and versions are sent. The
[Dependency audit workflow](.github/workflows/audit.yml) runs it for pull
requests that change `pyproject.toml` or `uv.lock`, on pushes to `main`,
weekly (Mondays 09:00 IST) and on demand. It is reported separately from
`CI result`.

If the audit fails:

1. If it reports **known vulnerabilities**, see which dependency pulls the
   package in with `uv tree --invert --package <name>`.
2. Update just that package with `uv lock --upgrade-package <name>`, run the
   checks above and open a pull request.
3. If it reports that it **could not complete**, the advisory service or
   network failed. Re-run the job; this is not a finding.

Advisories are never ignored by default. If one must be, list its single ID
under `[tool.uv.audit] ignore` in `pyproject.toml` with a comment explaining
why.

GitHub disables scheduled workflows after 60 days without repository
activity; re-enable the audit from the Actions tab if that happens.

### Dependency updates

Dependabot proposes updates weekly (Mondays 09:00 IST), for the Python
dependencies in `pyproject.toml` and `uv.lock` and for the GitHub Actions used
by the workflows. Minor and patch updates are grouped per ecosystem, major
updates arrive as separate pull requests, and routine updates wait 7 days
after release. Security updates are not delayed. Update pull requests run the
same CI checks and are never merged automatically.

uv is pinned in the workflows together with the SHA-256 checksums of its
release archives. Update the version and checksums together, in all three
workflow files.

Recommended repository settings include Dependency graph,
Dependabot alerts, Dependabot security updates and
`CI result` as a required status check for `main`.
