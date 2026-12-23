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

## Git branch cleanup (CLI)
`git-branch-cleanup` finds local branches whose remote branch was deleted after
being merged, explains every decision, and deletes only what it can prove is
safe. It is deliberately not called `git-clean` (Git's `git clean` deletes
untracked files).

- Install from a checkout (installs both `jwt-decode` and `git-branch-cleanup`):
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
