# git-branch-cleanup Specification

## Purpose

Lets a developer identify obsolete local Git branches in one working tree, understand why each branch is or is not eligible for removal, and delete only branches that are provably merged and whose upstream has been verified as removed, without risking unmerged work.

## Requirements

### Requirement: Command identity
The system SHALL provide a console command named `git-branch-cleanup`. It SHALL NOT be installed under the name `git-clean`. `git-branch-cleanup --help` SHALL describe every option and state that the default mode is a read-only preview.

#### Scenario: Help output
- **WHEN** the user runs `git-branch-cleanup --help`
- **THEN** the command exits 0 and prints usage for `--dry-run`, `--refresh`, `--apply`, `--base`, `--remote` and `--protect`, including a statement that nothing is changed unless `--refresh` or `--apply` is given

### Requirement: Option validation
`--apply` SHALL NOT be combinable with `--dry-run`. `--apply` SHALL imply a refresh, so `--refresh --apply` is accepted and equivalent to `--apply`. `--dry-run` alone or with `--refresh` SHALL never delete branches. Invalid combinations SHALL exit with status 2 before any Git command that could modify state is run.

#### Scenario: Conflicting options
- **WHEN** the user runs `git-branch-cleanup --dry-run --apply`
- **THEN** the command exits with status 2, reports the conflict, and runs no fetch and no deletion

#### Scenario: Refresh with dry-run
- **WHEN** the user runs `git-branch-cleanup --dry-run --refresh`
- **THEN** the selected remote is refreshed, the preview is shown, and no local branch is deleted

### Requirement: Repository discovery
The system SHALL operate on exactly one repository: the non-bare Git working tree containing the current directory. It SHALL work when invoked from any subdirectory of that working tree and SHALL report the working tree's top-level path.

#### Scenario: Invocation from repository root
- **WHEN** the command is run at the top level of a working tree
- **THEN** the report shows that directory as the repository path

#### Scenario: Invocation from a nested directory
- **WHEN** the command is run from `<repo>/a/b`
- **THEN** the report shows `<repo>` as the repository path and analyses that repository's branches

#### Scenario: Not a Git repository
- **WHEN** the command is run in a directory that is not inside any Git repository
- **THEN** the command exits with status 1 with a message stating that no Git working tree was found, and runs no other Git command

#### Scenario: Bare repository
- **WHEN** the command is run inside a bare repository or inside a `.git` directory
- **THEN** the command exits with status 1 stating that a non-bare working tree is required

### Requirement: Git availability
The system SHALL verify that a `git` executable is available and that its version is at least 2.36 before analysing branches. A missing or too-old Git SHALL produce a clear error and exit status 1.

#### Scenario: Git missing
- **WHEN** no `git` executable can be found on `PATH`
- **THEN** the command exits with status 1 and reports that Git could not be found, without a Python traceback

#### Scenario: Git too old
- **WHEN** `git --version` reports a version lower than 2.36
- **THEN** the command exits with status 1 and reports the detected and required versions

### Requirement: Git command failures are diagnosed
Any Git command that fails, cannot be parsed, or exceeds its time limit SHALL cause the command to stop the current operation, print the failing Git subcommand and its error output, and exit with status 1. Output SHALL NOT contain Python tracebacks for these expected failures.

#### Scenario: Git command times out
- **WHEN** a Git command does not complete within its time limit
- **THEN** the command reports which Git operation timed out and exits with status 1 without deleting any branch

### Requirement: Credentials are not displayed
The system SHALL NOT print remote URLs. Any user-information component (`user[:password]@`) of a URL appearing in relayed Git error output SHALL be masked before display.

#### Scenario: Fetch error containing credentials
- **WHEN** a refresh fails and Git's error output contains `https://alice:s3cret@example.com/repo.git`
- **THEN** the displayed message contains `https://***@example.com/repo.git` and does not contain `alice` or `s3cret`

### Requirement: Branch names are never interpreted as options or shell syntax
Branch names SHALL be passed to Git only as discrete arguments, never through a shell and never in a position where Git could parse them as options. Branch names containing valid punctuation or non-ASCII characters SHALL be reported and processed exactly.

#### Scenario: Unicode and punctuation in branch names
- **GIVEN** local branches named `feature/añadir-π`, `fix/a.b_c+d`, and `user/o'neil`
- **WHEN** the preview runs
- **THEN** each branch appears in the report with its exact name and is classified like any other branch

#### Scenario: Shell metacharacters in branch names
- **GIVEN** a local branch named `x;touch-pwned` that is otherwise eligible
- **WHEN** the branch is deleted via `--apply`
- **THEN** exactly that branch is deleted and no file named `touch-pwned` or `pwned` is created

### Requirement: Default mode is a read-only preview
Running the command with no options, or with `--dry-run` alone, SHALL NOT contact any remote and SHALL NOT modify any ref, reflog, Git configuration, index, working-tree file, or stash. It SHALL use only locally recorded remote-tracking information.

#### Scenario: Preview leaves the repository untouched
- **GIVEN** a repository with merged branches whose upstreams are absent locally
- **WHEN** the user runs `git-branch-cleanup`
- **THEN** the output of `git for-each-ref` (all refs), `git config --local --list`, the index file contents, and `git status --porcelain` are identical before and after, and no branch is deleted

#### Scenario: Preview does not contact the remote
- **GIVEN** the selected remote's URL points to a location that no longer exists
- **WHEN** the user runs `git-branch-cleanup`
- **THEN** the preview completes with exit status 0 using local remote-tracking refs

### Requirement: Remote selection
When `--remote NAME` is given, NAME SHALL be an existing remote, otherwise the command exits with status 2. Without `--remote`, the single configured remote SHALL be selected; if several remotes exist the command SHALL exit with status 2 and list them. With no remotes, the preview SHALL still run and deletion SHALL be disabled.

#### Scenario: Single remote with a non-standard name
- **GIVEN** the only remote is named `upstream`
- **WHEN** the user runs `git-branch-cleanup`
- **THEN** `upstream` is shown as the selected remote

#### Scenario: Multiple remotes without --remote
- **GIVEN** remotes `origin` and `fork`
- **WHEN** the user runs `git-branch-cleanup` or `git-branch-cleanup --apply`
- **THEN** the command exits with status 2, lists `origin` and `fork` as choices for `--remote`, does not prefer `origin`, and performs no fetch and no other mutation

#### Scenario: Unknown remote
- **WHEN** the user runs `git-branch-cleanup --remote nope` and no remote `nope` exists
- **THEN** the command exits with status 2 and lists the configured remotes

#### Scenario: Repository without remotes
- **GIVEN** a repository with no remotes
- **WHEN** the user runs `git-branch-cleanup`
- **THEN** every branch is listed as skipped, the report states that deletion is unavailable because no remote is configured, and the exit status is 0

### Requirement: Merge base selection
With `--base REF`, REF SHALL resolve unambiguously to one local branch or remote-tracking ref, else exit status 2. Without `--base`, an offline preview SHALL use `refs/remotes/<remote>/HEAD`, labelled unverified. If no base can be determined, the report SHALL say why and how to fix it, and deletion SHALL be disabled.

#### Scenario: Default base from remote HEAD
- **GIVEN** `refs/remotes/origin/HEAD` points to `refs/remotes/origin/trunk`
- **WHEN** the user runs `git-branch-cleanup --remote origin`
- **THEN** the report shows `Base: origin/trunk` marked as not verified against the remote, and merge status is evaluated against it

#### Scenario: Remote HEAD unknown offline
- **GIVEN** `refs/remotes/origin/HEAD` does not exist and `--base` is not given
- **WHEN** the user runs `git-branch-cleanup`
- **THEN** the base is reported as undetermined with a suggestion to use `--base` or `--refresh`, and the exit status is 0

#### Scenario: No guessing of main or master
- **GIVEN** `refs/remotes/origin/HEAD` does not exist but `origin/main` does
- **WHEN** the user runs `git-branch-cleanup`
- **THEN** the base is reported as undetermined rather than assumed to be `origin/main`

### Requirement: Remote default branch is verified during refresh
During `--refresh` or `--apply`, the system SHALL ask the remote which branch its HEAD points to and SHALL NOT rely on fetch to update `refs/remotes/<remote>/HEAD`. Without `--base`, the verified branch's remote-tracking ref SHALL be the base; a disagreeing local `refs/remotes/<remote>/HEAD`, or an unadvertised remote HEAD, SHALL disable deletion with instructions.

#### Scenario: Remote HEAD verified
- **GIVEN** the remote's HEAD points to `refs/heads/trunk` and local `refs/remotes/origin/HEAD` points to `refs/remotes/origin/trunk`
- **WHEN** the user runs `git-branch-cleanup --refresh`
- **THEN** the report shows `Base: origin/trunk` marked as verified against the remote

#### Scenario: Outdated local remote HEAD
- **GIVEN** the remote's HEAD was changed from `main` to `trunk` but local `refs/remotes/origin/HEAD` still points to `refs/remotes/origin/main`
- **WHEN** the user runs `git-branch-cleanup --apply` without `--base`
- **THEN** no branch is deleted, the report states that the local default branch record is outdated and suggests `git remote set-head origin --auto` or `--base`, `refs/remotes/origin/HEAD` is not modified, and the exit status is 1

#### Scenario: Local remote HEAD missing but remote advertises it
- **GIVEN** local `refs/remotes/origin/HEAD` does not exist and the remote's HEAD points to `refs/heads/main`
- **WHEN** the user runs `git-branch-cleanup --refresh`
- **THEN** the base is `origin/main`, reported as verified from the remote

#### Scenario: Remote does not advertise HEAD
- **GIVEN** the remote has no resolvable HEAD and `--base` is not given
- **WHEN** the user runs `git-branch-cleanup --apply`
- **THEN** no branch is deleted, the report suggests `--base`, and the exit status is 1

#### Scenario: Explicit base
- **WHEN** the user runs `git-branch-cleanup --base origin/release`
- **THEN** the report shows `Base: origin/release` and merge status is evaluated against that ref

#### Scenario: Ambiguous or unresolvable base
- **WHEN** `--base` names a ref that does not exist, resolves to a non-commit, or is ambiguous between a branch and a tag
- **THEN** the command exits with status 2 explaining the problem

### Requirement: Upstream classification
Each local branch SHALL be assigned exactly one upstream state from structured ref and configuration data, never from human-readable output or commit messages: no upstream; tracks a local branch; tracks another remote; active upstream on selected remote; upstream absent on selected remote; or ambiguous (configured upstream not mappable to a remote-tracking ref).

#### Scenario: Active upstream
- **GIVEN** branch `feature/search` tracks `origin/feature/search`, which exists
- **WHEN** the preview runs with remote `origin`
- **THEN** `feature/search` is skipped with reason `Active upstream`

#### Scenario: Upstream absent
- **GIVEN** branch `feature/login` tracks `origin/feature/login`, which no longer exists locally
- **WHEN** the preview runs with remote `origin`
- **THEN** `feature/login` is classified as having its upstream absent

#### Scenario: Never had an upstream
- **GIVEN** branch `local-experiment` has no `branch.local-experiment.remote` configuration
- **WHEN** the preview runs
- **THEN** `local-experiment` is skipped with reason `No upstream`

#### Scenario: Tracks a different remote
- **GIVEN** remotes `origin` and `fork`, and branch `wip` tracks `fork/wip`, which no longer exists
- **WHEN** the preview runs with `--remote origin`
- **THEN** `wip` is skipped with a reason naming remote `fork`

#### Scenario: Upstream not covered by fetch refspec
- **GIVEN** a single-branch clone whose fetch refspec covers only `main`, and branch `topic` configured to merge `refs/heads/topic` from `origin`
- **WHEN** the preview runs
- **THEN** `topic` is skipped with a reason stating its upstream state cannot be verified

#### Scenario: Commit subjects do not affect classification
- **GIVEN** a branch with an active upstream whose tip commit subject is `remove gone origin handling`, and a local-only branch whose subject is `origin gone`
- **WHEN** the preview runs
- **THEN** the first is skipped as `Active upstream` and the second as `No upstream`

### Requirement: Merge classification
A branch SHALL be considered merged only if its current tip commit is an ancestor of, or equal to, the selected base. Squash merges, rebase merges, cherry-picks, a deleted upstream, or a closed pull request SHALL NOT be treated as evidence of merging.

#### Scenario: Merged branch
- **GIVEN** branch `feature/login`'s tip is reachable from `origin/main`
- **WHEN** merge status is evaluated against base `origin/main`
- **THEN** the branch is classified as merged

#### Scenario: Unmerged branch
- **GIVEN** branch `feature/payment` has a commit not reachable from the base
- **WHEN** the preview runs
- **THEN** `feature/payment` is skipped with reason `Contains unmerged commits`

#### Scenario: Squash-merged branch
- **GIVEN** branch `feature/squashed` whose changes were squash-merged into `origin/main` and whose upstream was deleted
- **WHEN** the user runs `git-branch-cleanup --apply`
- **THEN** `feature/squashed` is skipped with reason `Contains unmerged commits` and is not deleted

### Requirement: Protected branches
The system SHALL never select as a candidate: the current branch; any branch checked out in any worktree; the default branch (`<remote>/HEAD` target name and `init.defaultBranch`); the base branch; `main`, `master`, `develop`, `development`; and any branch matching a `--protect` pattern or `branch-cleanup.protect` Git config value.

#### Scenario: Built-in protected name
- **GIVEN** a branch `develop` whose upstream is absent and whose tip is merged into the base
- **WHEN** the user runs `git-branch-cleanup --apply`
- **THEN** `develop` is skipped with reason `Protected branch` and is not deleted

#### Scenario: Current branch
- **GIVEN** the user has `feature/login` checked out and its upstream is absent and merged
- **WHEN** the preview runs
- **THEN** `feature/login` is skipped with reason `Current branch`

#### Scenario: Branch checked out in a linked worktree
- **GIVEN** a linked worktree has `feature/profile` checked out, its upstream is absent, and it is merged
- **WHEN** the user runs `git-branch-cleanup --apply`
- **THEN** `feature/profile` is skipped with reason `Checked out in another worktree` and is not deleted

#### Scenario: Non-standard default branch
- **GIVEN** `origin/HEAD` points to `origin/trunk` and a local branch `trunk` has an absent upstream
- **WHEN** the preview runs
- **THEN** `trunk` is skipped with reason `Default branch`

#### Scenario: User-protected pattern
- **WHEN** the user runs `git-branch-cleanup --protect 'release/*'`
- **THEN** every branch whose full short name matches `release/*` is skipped with reason `Protected branch`

#### Scenario: Protection from Git configuration
- **GIVEN** `git config --add branch-cleanup.protect hotfix` has been run in the repository
- **WHEN** the preview runs
- **THEN** branch `hotfix` is skipped with reason `Protected branch`

#### Scenario: Protection sources are combined
- **GIVEN** `branch-cleanup.protect` is `release/*` in Git configuration
- **WHEN** the user runs `git-branch-cleanup --protect 'hotfix-*'`
- **THEN** branches matching `release/*`, `hotfix-*`, and the built-in names are all protected; no source removes a protection added by another

#### Scenario: Git configuration is only read
- **WHEN** the command runs in any mode
- **THEN** it never writes, adds, or removes Git configuration values itself

### Requirement: Branches involved in an in-progress operation
A branch being rebased or bisected in any worktree (where `HEAD` is detached and the branch is not shown as checked out) SHALL be protected. If such an operation is detected but the branch it belongs to cannot be determined, deletion SHALL be disabled for the whole invocation.

#### Scenario: Rebase in progress in a linked worktree
- **GIVEN** a linked worktree is in the middle of rebasing `feature/rebasing`, whose upstream is absent and whose original tip is merged
- **WHEN** the user runs `git-branch-cleanup --apply`
- **THEN** `feature/rebasing` is skipped with a reason naming the rebase and the worktree, and is not deleted

#### Scenario: Unidentifiable in-progress operation
- **GIVEN** a worktree has a rebase state directory whose branch name record is missing or unreadable
- **WHEN** the user runs `git-branch-cleanup --apply`
- **THEN** no branch is deleted, the report explains that an in-progress operation could not be attributed to a branch, and the exit status is 1

### Requirement: Deletion eligibility
A branch SHALL be a candidate only if all hold: upstream configured on the selected remote; that upstream absent after a successful refresh in this invocation; tip merged into the base; tip also merged into `HEAD` (so `git branch -d` accepts it); not protected; and its state fully determined.

#### Scenario: Eligible branch
- **GIVEN** branch `feature/login` tracks `origin/feature/login`, the remote branch was deleted, the tip is merged into `origin/main` and into the current `HEAD`, and none of the protection rules apply
- **WHEN** the user runs `git-branch-cleanup --refresh`
- **THEN** `feature/login` is listed under `Candidates` with reason `Upstream gone, merged`

#### Scenario: Missing upstream alone is insufficient
- **GIVEN** branch `feature/x` whose upstream is absent but which has unmerged commits
- **WHEN** the user runs `git-branch-cleanup --apply`
- **THEN** `feature/x` is not deleted

#### Scenario: Merged into base but not into HEAD
- **GIVEN** the current branch `main` is behind `origin/main`, and `feature/late` is merged into `origin/main` but not into `main`
- **WHEN** the user runs `git-branch-cleanup --refresh`
- **THEN** `feature/late` is skipped with a reason stating it is not merged into the current HEAD and that updating the current branch would allow deletion

#### Scenario: Unverified absence is only a potential candidate
- **GIVEN** a branch meeting every other condition, and no refresh in this invocation
- **WHEN** the user runs `git-branch-cleanup`
- **THEN** the branch is listed under `Potential candidates (not verified against remote)` and not under `Candidates`

### Requirement: Preview report
The report SHALL show the repository path (home directory abbreviated as `~`), current branch (or `(detached HEAD)`), selected remote, base or why it is undetermined, whether a refresh occurred, candidates, skipped branches each with one reason, and a summary line with candidate and skipped counts.

#### Scenario: Report layout
- **GIVEN** two eligible and five skipped branches after a successful refresh
- **WHEN** the user runs `git-branch-cleanup --refresh`
- **THEN** the output contains `Repository:`, `Current branch:`, `Remote:`, `Base:`, a refresh status line, a `Candidates` section with two branches, a `Skipped` section with five branches each with a reason, and `Summary: 2 candidates, 5 skipped`

#### Scenario: Detached HEAD
- **GIVEN** `HEAD` is detached
- **WHEN** the preview runs
- **THEN** `Current branch: (detached HEAD)` is shown and classification of all local branches proceeds

#### Scenario: Empty repository
- **GIVEN** a freshly initialised repository with no commits
- **WHEN** the preview runs
- **THEN** the command exits 0 and reports `Summary: 0 candidates, 0 skipped`

### Requirement: Refresh status is reported accurately
The report SHALL state whether remote information was refreshed in this invocation. Without a refresh it SHALL state that upstream state comes from local remote-tracking refs and is unverified. After a successful refresh it SHALL name the refreshed remote.

#### Scenario: No refresh
- **WHEN** the user runs `git-branch-cleanup`
- **THEN** the output states that the remote was not refreshed and that upstream status is based on local remote-tracking refs

#### Scenario: Successful refresh
- **WHEN** the user runs `git-branch-cleanup --refresh --remote origin` and the fetch succeeds
- **THEN** the output states that `origin` was refreshed in this run

### Requirement: Scoped remote refresh
A refresh SHALL fetch only the selected remote using its configured fetch refspecs, prune only that remote's remote-tracking refs, and SHALL NOT fetch, create, prune, or delete tags or any ref outside `refs/remotes/<remote>/`, regardless of user `fetch.*` or `remote.*` configuration.

#### Scenario: Mirror or custom fetch configuration refused
- **GIVEN** the selected remote has `remote.<r>.mirror=true`, no fetch refspec, or a fetch refspec whose destination lies outside `refs/remotes/<r>/` (for example `refs/tags/*:refs/tags/*`)
- **WHEN** the user runs `git-branch-cleanup --refresh` or `--apply`
- **THEN** no fetch is performed, the report explains which configuration is unsupported, no branch is deleted, and the exit status is 1

#### Scenario: Only the selected remote is contacted
- **GIVEN** remotes `origin` and `fork` where `fork`'s URL is unreachable
- **WHEN** the user runs `git-branch-cleanup --refresh --remote origin`
- **THEN** the refresh succeeds

#### Scenario: Tags are not pruned
- **GIVEN** a local tag `v1` that no longer exists on the remote, and `fetch.pruneTags=true` in the repository configuration
- **WHEN** the user runs `git-branch-cleanup --refresh`
- **THEN** tag `v1` still exists afterwards

#### Scenario: Other remotes untouched
- **GIVEN** remotes `origin` and `fork`, and a stale ref `refs/remotes/fork/old`
- **WHEN** the user runs `git-branch-cleanup --refresh --remote origin`
- **THEN** `refs/remotes/fork/old` still exists afterwards

#### Scenario: Refresh-only does not delete local branches
- **GIVEN** an eligible branch `feature/login`
- **WHEN** the user runs `git-branch-cleanup --refresh`
- **THEN** `feature/login` still exists afterwards

### Requirement: Failed refresh disables deletion
If the refresh fails, times out, or exits non-zero, the system SHALL report the (credential-masked) error, delete nothing, and exit with status 1.

#### Scenario: Unreachable remote during apply
- **GIVEN** the selected remote's URL points to a path that does not exist and a branch would otherwise be eligible
- **WHEN** the user runs `git-branch-cleanup --apply`
- **THEN** no confirmation prompt is shown, no local branch is deleted, and the exit status is 1

### Requirement: Apply requires explicit interactive confirmation
`--apply` SHALL refresh, recalculate eligibility, print the exact branches (name and short tip) to delete, and ask for confirmation defaulting to No. Only an explicit yes SHALL proceed. If standard input is not a terminal, it SHALL print the list, delete nothing, and exit with status 1.

#### Scenario: Declining confirmation
- **GIVEN** one eligible branch
- **WHEN** the user runs `git-branch-cleanup --apply` and answers `n` (or presses Enter)
- **THEN** no branch is deleted, the output states that nothing was deleted, and the exit status is 0

#### Scenario: Non-interactive execution
- **GIVEN** one eligible branch
- **WHEN** the user runs `git-branch-cleanup --apply` with standard input redirected from `/dev/null` or a pipe containing `y`
- **THEN** the candidate list is printed, no branch is deleted, the output states that interactive confirmation is required, and the exit status is 1

#### Scenario: Nothing to delete
- **GIVEN** no eligible branches after a successful refresh
- **WHEN** the user runs `git-branch-cleanup --apply`
- **THEN** no confirmation is requested and the command exits 0

### Requirement: Revalidation before each deletion
Immediately before deleting each confirmed branch, the system SHALL re-read and compare with the confirmed state: branch tip; `HEAD` ref and tip; base ref and tip; upstream configuration and its absence; worktree usage; protection rules; and merge status. Any difference SHALL skip that branch with the reason reported.

#### Scenario: HEAD moved after confirmation
- **GIVEN** two branches were confirmed while `HEAD` was at `main@abc1234`
- **WHEN** `main` advances before the deletion step
- **THEN** both branches are skipped with a reason stating that `HEAD` changed since confirmation, and the exit status is 1

#### Scenario: Base moved after confirmation
- **GIVEN** a branch was confirmed against base `origin/main` at `def5678`
- **WHEN** `refs/remotes/origin/main` changes before the deletion step
- **THEN** the branch is skipped with a reason stating that the base changed since confirmation

#### Scenario: Upstream configuration changed after confirmation
- **GIVEN** a confirmed branch `feature/login`
- **WHEN** `branch.feature/login.merge` is changed before its deletion step
- **THEN** `feature/login` is skipped with a reason stating its upstream configuration changed

#### Scenario: Branch tip changed after confirmation
- **GIVEN** `feature/login` was confirmed at tip `abc1234`
- **WHEN** a new commit is added to `feature/login` before its deletion step
- **THEN** `feature/login` is not deleted and is reported as skipped because its tip changed

#### Scenario: Branch checked out after confirmation
- **GIVEN** `feature/login` was confirmed for deletion
- **WHEN** it is checked out in a new worktree before its deletion step
- **THEN** `feature/login` is not deleted and is reported as skipped

### Requirement: Safe deletion only
Deletion SHALL use only Git's safe delete (`git branch -d`); a Git refusal SHALL be reported as a failure for that branch. The system SHALL NOT force-delete, delete remote branches or tags, push, check out, stash, reset, clean, or otherwise bypass Git safety checks, and SHALL offer no force option.

#### Scenario: Git refuses deletion
- **WHEN** Git's safe delete exits non-zero for a confirmed branch
- **THEN** that branch still exists, is reported as failed with Git's message, and remaining branches are still processed

#### Scenario: Remote branches and tags preserved
- **GIVEN** a remote with branches and tags, and the local repository with tags
- **WHEN** the user runs `git-branch-cleanup --apply` and confirms
- **THEN** the remote's `refs/heads/*` and `refs/tags/*` and the local `refs/tags/*` are unchanged

#### Scenario: No force option
- **WHEN** the user runs `git-branch-cleanup --apply --force`
- **THEN** the command exits with status 2 reporting an unknown option

### Requirement: Outcome summary and exit status
After `--apply`, the system SHALL list deleted, skipped, and failed branches with reasons and a summary line. The exit status SHALL be 0 when every confirmed branch was deleted (or the user declined), and 1 when any was skipped by revalidation or failed.

#### Scenario: Partial failure
- **GIVEN** two confirmed branches where the first is deleted and Git refuses the second
- **WHEN** the deletion phase completes
- **THEN** the output lists one deleted and one failed branch with Git's reason, and the exit status is 1

#### Scenario: Full success
- **GIVEN** two confirmed branches that both delete successfully
- **WHEN** the deletion phase completes
- **THEN** the output reports `2 deleted, 0 skipped, 0 failed` and the exit status is 0
