# dev-utils
Developer Utility scripts and tools

## JWT decoder (CLI)
Inspect JWTs quickly from the terminal.

- Install with pipx (from Git):
  ```bash
  pipx install --python "$(uv python find 3.13)" "git+https://github.com/codespider/dev-utils.git@main"
  ```

- Usage:
  ```bash
  jwt-decode "<jwt>"
  jwt-decode --file token.jwt
  # verify (optional)
  jwt-decode --verify --jwks https://www.googleapis.com/oauth2/v3/certs --aud <aud> --iss https://accounts.google.com
  ```

Note: pretty timestamps are shown by default. Use `--raw` to print raw epoch values.

**Sensitive tokens.** A token passed as an argument can end up in your shell
history and is visible to other local users in process listings. For real
credentials prefer `--file token.jwt` or standard input
(`jwt-decode < token.jwt`).

**Errors.** A failure prints one `Error: …` line with a fixed message. The
tool never echoes the token, the `--jwks` URL, JWKS response content or
library error text. To diagnose a problem, set `JWT_DECODE_DEBUG=1` to show
the underlying traceback. Debug output may contain sensitive data (tokens,
URLs with credentials), so do not share it unredacted.

**Exit status.**

| Status | Meaning |
|---|---|
| 0 | Token decoded (and verified, with `--verify`) |
| 1 | Malformed token, unreadable input, JWKS retrieval failure, failed verification, or an unexpected internal error |
| 2 | Usage error (no token input, `--file` cannot be opened, `--verify` without `--jwks`) |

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

Requires Python 3.13 or newer and [uv](https://docs.astral.sh/uv/).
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
