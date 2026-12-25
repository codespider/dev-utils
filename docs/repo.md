# Repository organizer: `repo`

[← Back to the README](../README.md)

`repo` keeps the Git checkouts under one root directory navigable. It lists
them for shell navigation, shows their state at a glance, clones new ones to a
predictable place and fast-forwards the ones that can be updated safely. It
never moves, deletes or reorganises existing checkouts.

Use it when you keep many repositories under a single directory such as
`~/code` and want to see which ones have uncommitted work, or bring the clean
ones up to date in one step.

## Usage

Global options (`--root`, `--layout`) come **before** the subcommand:

```bash
repo                                  # same as repo ls
repo ls                               # one absolute path per line, sorted
repo ls --null | xargs -0 -n1 echo    # NUL-separated, for paths with newlines
repo status                           # offline overview
repo pull --dry-run                   # local eligibility checks only
repo pull                             # fetch and fast-forward eligible checkouts
repo clone git@github.com:codespider/dev-utils.git
repo settings plan owner/repository   # remote GitHub settings, see the guide
repo --root ~/src --layout hierarchical ls
```

`repo` requires Git 2.36 or newer; `repo ls` itself runs no Git command.

## Repository root

The root is `--root DIR`, else `$REPO_HOME` if it is set and not empty, else
`~/code`. It is read on every run, and `~` and relative paths are expanded.
The root must already exist and must not itself be a repository; `repo` never
creates it. `repo` never changes environment variables or shell startup
files.

## Layouts and discovery

Discovery finds both layouts without moving anything:

| Layout | Checkout path | Depth below the root |
|---|---|---|
| flat | `<root>/<repo>` | 1 |
| hierarchical | `<root>/<host>/<namespace>/<repo>`, with 1–3 namespace segments (for example GitLab subgroups) | 3–5 |

`--layout auto` (the default) lists both; `--layout flat` and
`--layout hierarchical` restrict the listing to one of them.

Discovery:

- looks at most 5 levels below the root;
- recognises ordinary clones and linked worktrees (a `.git` directory or
  file), and skips bare repositories;
- never descends into a repository, so nested repositories and submodules are
  not listed separately;
- skips hidden directories, `node_modules`, `__pycache__`, `site-packages`,
  `bower_components` and any directory containing `pyvenv.cfg` (a Python
  virtual environment);
- never follows symbolic links to directories. A symlink that points directly
  at a working tree is listed under its own path, and each working tree is
  listed only once;
- reports unreadable directories on standard error and continues.

## `repo ls`

Prints absolute paths only, one per line, sorted case-insensitively by their
path below the root. There are no colours or headers, and diagnostics go to
standard error. An empty root prints nothing and exits 0. Paths containing a
newline are omitted unless you use `--null`.

## `repo status`

Read-only and offline; nothing is fetched:

```text
Repository      Branch       State      Tracking
-------------------------------------------------------
dev-utils       main         clean      up-to-date
experiment-deck master       clean      no upstream
inference-lab   feature/ui   modified   ahead 2

Summary: 3 repositories, 2 clean, 1 not clean, 0 errors
Tracking reflects each repository's remote-tracking refs as of its last fetch; nothing was fetched.
```

State is one of `clean`, `untracked`, `modified`, `conflicted`, or an
operation in progress (`merging`, `rebasing`, `applying`, `cherry-picking`,
`reverting`, `bisecting`). Tracking is `up-to-date`, `ahead N`, `behind N`,
`ahead N, behind M`, `no upstream`, `upstream gone`, `detached` or
`no commits`. Ahead and behind counts reflect your last fetch.

## `repo clone`

`repo clone URL` accepts these URL forms:

- `https://host/namespace/name[.git]`
- `ssh://[user@]host[:port]/namespace/name[.git]`
- `[user@]host:namespace/name[.git]` (SCP-like syntax)

For example:

```bash
repo clone https://github.com/codespider/dev-utils.git
repo clone git@github.com:codespider/dev-utils.git
repo --layout hierarchical clone ssh://git@github.com/codespider/dev-utils.git
```

By default (`auto` and `flat`) it clones to `<root>/<name>`, next to your
existing flat checkouts. `--layout hierarchical` clones to
`<root>/<host>/<namespace>/<name>` (a namespace is required, with at most 3
segments). It prints only the new path, so `cd "$(repo clone URL)"` works.

- Rejected before anything is touched: `http://`, `git://`, `file://` and
  other schemes; URLs with an embedded password (use a Git credential helper
  or SSH); query strings; `..`, `.` or empty path segments; and segments
  starting with `-` or `~`.
- It never overwrites: if the destination exists, even as an empty directory,
  it fails and, for a flat destination, suggests `--layout hierarchical`. It
  never switches layout by itself.
- The destination is reserved first. The clone runs in a hidden
  `.repo-clone-*` directory next to it and is then renamed into place, so a
  failed, timed-out or interrupted clone leaves behind only directories that
  already existed. One residual case remains: if another process deletes the
  reserved empty directory during the clone and creates its own empty
  directory there, that directory is replaced.
- Authentication is Git's own (SSH agent, credential helpers). `repo` stores
  no credentials and initialises no submodules. A clone times out after 30
  minutes.

## `repo pull`

`repo pull` updates checkouts one at a time, and only when a fast-forward is
safe. It changes your working trees: each eligible checkout's current branch
is moved forward to its remote's default branch.

### Eligibility

A checkout is considered only if **all** of these hold:

- `HEAD` is attached to a branch that has commits;
- the working tree is clean, including untracked files;
- no merge, rebase, cherry-pick, revert or bisect is in progress;
- the current branch has an upstream on a remote (not a local branch);
- the remote's default branch is known locally from `<remote>/HEAD`;
- the current branch has the same name as that default branch and tracks
  exactly `<remote>/<default>`, for any remote name and any default branch
  name;
- the remote is not a mirror, and its fetch refspec maps branches to
  `refs/remotes/<remote>/`;
- the upstream branch still exists.

Anything else is `SKIPPED` with the reason, for example
`dirty working tree (uncommitted changes)`, `untracked files present`,
`no upstream configured for 'master'` or
`on 'feature/ui', not the default branch 'main' of 'origin'`. The remote used
is the one your current branch tracks; there is no option to choose another.

If the default branch is unknown because `<remote>/HEAD` is missing, the
checkout is skipped with the remedy `git remote set-head <remote> --auto`.
`repo` never runs that command itself.

### What happens during an update

For each eligible checkout:

1. The remote is asked for its current default branch
   (`git ls-remote --symref`). If it differs from the cached
   `<remote>/HEAD`, the checkout is `FAILED` with the same
   `git remote set-head` remedy.
2. Only that one branch is fetched into `refs/remotes/<remote>/<default>`.
   No tags, no pruning, no submodules and no other configured refspecs.
3. The checkout is re-checked (branch, commit, upstream, remote URL, clean
   state). If anything changed, it is `FAILED` and left unmodified.
4. It is fast-forwarded with `git merge --ff-only --no-overwrite-ignore`, so a
   locally ignored file is never overwritten by an incoming tracked file.

Network commands time out after 120 seconds. A branch that is only ahead of
its upstream is `UNCHANGED`. A diverged branch is `FAILED`, and so is any Git
error (network, authentication, timeout). The batch always continues with the
next checkout.

`repo pull` never rebases, creates merge commits, switches or deletes
branches, stashes, resets, cleans, pushes, updates submodules or writes Git
configuration.

**Git hooks run as with plain Git** (for example `post-merge`), so only run
`repo pull` on repositories you trust.

### Report and undo

```text
UPDATED     dev-utils             0f4c…9a1e..7b2d…c3f0 (2 commits)
UNCHANGED   awesome-python-talks  up to date
SKIPPED     inference-lab         dirty working tree (uncommitted changes)
SKIPPED     experiment-deck       no upstream configured for 'master'
FAILED      horizon-radar         diverged from origin/main: ahead 1, behind 3

Summary: 1 updated, 1 unchanged, 2 skipped, 1 failed
```

`UPDATED` lines show the full 40-character original and new commit IDs
(shortened with `…` above). To undo an update, use the **original** ID from
the report rather than `HEAD@{1}`, which later Git commands move:
`git -C path/to/checkout reset --keep ORIGINAL_ID`. Nothing is rolled back
automatically.

### Dry run

`repo pull --dry-run` performs only the local eligibility checks above and
labels each checkout `ELIGIBLE`, `SKIPPED` or `FAILED`. It does not contact
any remote, so it cannot know whether new commits are waiting or whether a
fast-forward will be possible. It changes nothing.

### Interruption

On Ctrl-C the checkout being processed is reported as `INTERRUPTED`,
remaining checkouts are not started, and the summary says how many were not
processed. Check the interrupted checkout with `git status`.

## Repository settings

`repo settings audit|plan|apply` manages GitHub repository settings on github.com.
It needs the GitHub CLI instead of a local checkout, ignores `--root` and
`--layout`, and is described in [Repository settings](repo-settings.md).

## Exit status

| Status | Meaning |
|---|---|
| 0 | Success, including policy-based skips and dry runs |
| 1 | A repository operation failed (`FAILED` lines, `status` error rows, clone failure, destination exists, Git missing or older than 2.36) |
| 2 | Invalid usage or configuration (bad option or layout, missing or unreadable root, root is a repository, rejected clone URL) |
| 130 | Interrupted |

`repo settings audit` additionally exits 3 when it finds drift or cannot verify compliance; no other
subcommand does (see [Repository settings](repo-settings.md#exit-status)).

## Shell navigation (`rcd`)

`repo` cannot change your shell's directory, so navigation is an optional
shell function. It works in Bash and Zsh and needs
[fzf](https://github.com/junegunn/fzf); without fzf it says so and returns an
error. Nothing is installed for you: paste the function into your own
`~/.bashrc` or `~/.zshrc` if you want it.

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

`rcd` opens the picker; `rcd infer` pre-fills the query with `infer`.
Cancelling leaves you where you were, and paths with spaces work.

## Migrating from `scripts`

`repo` replaces the 2019 repository organizer from
[old-repos/scripts](https://github.com/old-repos/scripts) (historical
implementation reference: commit `4c51609`), which cloned repositories into
`<host>/<owner>/<repo>` folders and provided `repo ls`, `repo clone`,
`repo pull` and an `rcd` alias. dev-utils is an independent reimplementation
under the MIT licence that used the original only as a behavioural reference;
no code was copied.

To migrate:

1. Run `ls -l /usr/local/bin/repo`, and remove that link only if it points to
   `scripts/main.py`.
2. Replace any `alias rcd=…` line in your shell configuration with the
   [function above](#shell-navigation-rcd).
3. Install dev-utils as described in the [README](../README.md#installation).

`REPO_HOME` keeps working. The old `repo1` command and the `parse` dependency
are gone. The main behaviour changes:

| Before | Now |
|---|---|
| Only `<root>/*/*/*` was listed, and the `~/code` fallback was not expanded | Flat and hierarchical checkouts, sorted, `~` expanded |
| `clone` ran shell commands, ignored failures and always cloned into `<host>/<owner>/<repo>` | No shell, validated URLs, never overwrites, flat by default, `--layout hierarchical` for the old structure |
| `pull` required `master`, missed untracked files, ran a plain `git pull` and stopped at the first error | Any default branch, untracked files count as dirty, verified fast-forward only, reported skip reasons, the batch continues, non-zero exit on failure |
| No status overview | `repo status` |
| `make install` linked into `/usr/local/bin` and edited `~/.zshrc` | `uv tool install`; the shell function is opt-in |

## Troubleshooting

### Command-name conflict with Android Repo

Google's Android Repo tool also installs a command called `repo` (Homebrew
`repo`, the Debian and Ubuntu `repo` package, or `~/bin/repo`). If both are
installed, whichever comes first on `PATH` wins silently. `type -a repo` lists
them in order. Reorder your `PATH`, or call dev-utils' copy by its full path
from `uv tool dir --bin`.

### A checkout is always skipped

Run `repo pull --dry-run` to see the reason:

- **`default branch of remote 'origin' unknown`**: run
  `git remote set-head origin --auto` in that checkout.
- **Not on the default branch**: `repo pull` updates only the default
  branch. Switch to it, or update the feature branch yourself.
- **Dirty or untracked files**: commit, stash or remove them first.

### A checkout fails with "diverged"

The local branch has commits that the remote does not have. `repo pull`
never merges or rebases; reconcile it yourself with `git pull --rebase` or
`git merge`.

### `Git 2.36 or newer is required`

Upgrade Git. `repo ls` works without Git, but `status`, `clone` and `pull`
need it.
