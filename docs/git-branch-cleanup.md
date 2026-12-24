# Git branch cleanup: `git-branch-cleanup`

[← Back to the README](../README.md)

`git-branch-cleanup` previews and safely removes local branches whose
upstream branch is gone and whose commits are already merged, as shown by
commit ancestry, into the base branch and the current `HEAD`. It explains the
decision for every branch, previews by default, and deletes only after you
confirm. It is
deliberately not called `git-clean`, because Git's `git clean` deletes
untracked files.

Use it after pull requests have been merged and their remote branches
deleted, when your local branch list has filled up with finished work.

## Usage

Run it anywhere inside a working tree. Each run handles one repository.

```bash
git-branch-cleanup                     # read-only preview (same as --dry-run)
git-branch-cleanup --dry-run           # the same preview, stated explicitly
git-branch-cleanup --refresh           # fetch and prune the remote's tracking refs, then preview
git-branch-cleanup --remote upstream   # choose the remote; required when there are several
git-branch-cleanup --base origin/release
git-branch-cleanup --protect 'release/*' --protect hotfix
```

Deleting branches requires `--apply`:

```bash
git-branch-cleanup --apply             # DELETES branches: refresh, list, confirm, then git branch -d
```

`git-branch-cleanup` requires Git 2.36 or newer.

## Preview, refresh and apply

| Mode | Contacts the remote | Changes remote-tracking refs | Deletes local branches |
|---|---|---|---|
| Preview (default, `--dry-run`) | No | No | No |
| `--refresh` | Yes: fetches the selected remote | Yes: fetches and prunes them | No |
| `--apply` | Yes: refreshes first | Yes | Only confirmed branches |

**Preview.** Nothing is fetched, pruned, deleted or reconfigured, and the
remote is not contacted. Upstream state comes from your local remote-tracking
refs, which may be out of date. Branches that look eligible are therefore
listed as potential candidates, "not verified against remote; use
--refresh". `--dry-run` cannot be combined with `--apply`.

**Refresh.** `--refresh` fetches only the selected remote, with its
configured refspecs, prunes its remote-tracking refs and checks its default
branch, then previews. It never touches tags and never deletes local
branches. It is refused for mirror remotes and for refspecs that write
outside `refs/remotes/<remote>/`.

**Apply.** `--apply` refreshes first, and stops if the refresh fails. It then
prints the exact branches and commits it would delete and asks for
confirmation. See [Applying and confirmation](#applying-and-confirmation).

## Which branches are deleted

A branch is deleted only if **all** of these hold:

1. It tracks a branch on the selected remote (`branch.<name>.remote` and
   `branch.<name>.merge`).
2. That remote branch is absent after a successful refresh in the same run.
3. Its tip is an ancestor of the base branch, and of the current `HEAD`.
   Otherwise `git branch -d` would refuse it; update your current branch
   first.
4. It is not protected, and its state is unambiguous.

Every branch is listed with the reason for its decision, for example
`Active upstream`, `No upstream`, `Tracks another remote`,
`Contains unmerged commits`, `Not merged into current HEAD` or
`Upstream gone, merged`.

## Protected branches

These are never candidates:

- the current branch;
- branches checked out, being rebased or being bisected in any linked
  worktree;
- the remote's default branch and `init.defaultBranch`;
- the base branch;
- `main`, `master`, `develop` and `development`;
- branches matching a `--protect PATTERN` option or the multi-valued Git
  configuration `branch-cleanup.protect`.

To protect a pattern permanently in one repository:

```bash
git config --add branch-cleanup.protect 'release/*'
```

All sources are combined, and none of them can remove another's protection.
Patterns use shell-style matching on the full branch name: `*` matches any
characters including `/`, `?` matches one character and `[...]` matches a
set. Matching is case-sensitive. The tool only reads Git configuration; it
never writes it.

## Why some merged branches are kept

A deleted remote branch only tells you that someone removed it. A branch is
deleted only if Git can also show, by commit ancestry, that its work is in
the base. Branches are therefore kept, with a reason, when:

- **The branch was squash-merged or rebased.** The base contains new commits
  with the same changes, not the branch's own commits. When Git cannot
  establish ancestry, the branch is reported as `Contains unmerged commits`.
  Check that its changes are on the base, then delete it yourself with
  `git branch -D`.
- **It has no upstream** (a local-only branch): `No upstream`.
- **It tracks another remote** than the selected one: `Tracks another remote`.
- **It tracks a local branch**: `Tracks a local branch`.
- **The upstream state cannot be verified**, for example because the upstream
  configuration is incomplete: `Upstream state cannot be verified`.
- **It is not merged into your current `HEAD`**, even if it is merged into the
  base: `Not merged into current HEAD`. Update your current branch and run
  again.

## Base branch

By default the base is the remote's default branch:

- The preview uses your local `<remote>/HEAD`, without verifying it.
- `--refresh` and `--apply` ask the remote directly. If your local
  `<remote>/HEAD` is outdated or missing, deletion is disabled until you run
  `git remote set-head <remote> --auto` or pass `--base`.

`main` and `master` are never guessed. `--base` accepts a branch or
remote-tracking ref.

## Remotes

Only the selected remote is considered. With a single remote it is selected
automatically; with several, `--remote` is required. Branches that track any
other remote are skipped.

## Applying and confirmation

`--apply` prints the exact branches and commits to delete, then asks
`Delete N branch(es)? [y/N]`:

- `y` or `yes` proceeds;
- Enter or `n` declines, and exits 0;
- end of input (Ctrl-D) aborts, and exits 1;
- if standard input is not a terminal, nothing is deleted.

Immediately before each deletion the tool re-reads the branch tip, `HEAD`, the
base, the upstream configuration, worktrees and protections. A branch where
anything changed since confirmation is skipped. Deletion uses
`git branch -d` only: there is no force option, and no remote branch or tag is
ever deleted.

## Recovering a branch

Each deleted branch is reported with the commit it pointed to, in a line such
as `feature/login was 8f307055500c`. To restore it, recreate the branch at
that commit:

```bash
git branch feature/login 8f307055500c
```

Use the branch name and commit ID from your own report. The commit stays in
the repository after the branch is deleted, until Git eventually prunes
unreachable commits.

## Limitations

- The final re-check and the deletion are separate steps, so the operation is
  not atomic. If another process changes the branch in the few milliseconds
  between them, Git's own `-d` check (merged into `HEAD`, not checked out) is
  the only safeguard left. Avoid running it while other tools are rewriting
  branches.
- Squash-merged and rebased branches usually need manual deletion (see
  [above](#why-some-merged-branches-are-kept)).
- Network operations time out after 120 seconds.

## Exit status

| Status | Meaning |
|---|---|
| 0 | Preview or refresh done, nothing to delete, all confirmed branches deleted, or you declined |
| 1 | Error, refused or failed refresh, deletion disabled under `--apply`, non-interactive `--apply` or aborted prompt, or any branch skipped or refused during deletion |
| 2 | Usage error (bad options, unknown remote, several remotes without `--remote`, invalid `--base`) |
| 130 | Interrupted during deletion (a partial summary is printed) |

## Troubleshooting

### "Potential candidates (not verified against remote)"

The default preview does not contact the remote. Run
`git-branch-cleanup --refresh` to verify which upstream branches are really
gone.

### Deletion is disabled because the default branch changed

Your cached `<remote>/HEAD` disagrees with the remote. Check the remote's
default branch, then run `git remote set-head origin --auto` (replace
`origin` with your remote), or pass `--base` explicitly.

### Several remotes

Pass `--remote NAME` to choose which remote's deleted branches to consider.

### A merged branch is not offered

See [Why some merged branches are kept](#why-some-merged-branches-are-kept).
The reason printed next to the branch says which rule applied.
