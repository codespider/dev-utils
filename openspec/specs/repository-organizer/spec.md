# repository-organizer Specification

## Purpose

Lets a developer keep local Git checkouts organised under one root directory: discover and list them for shell navigation, clone new repositories into a predictable location, see their state at a glance, and fast-forward eligible repositories in bulk without ever risking local work.

## Requirements

### Requirement: Command identity and subcommands
The system SHALL provide a console command named `repo` with subcommands `ls`, `status`, `clone`, `pull` and the group `settings` (subcommands `audit`, `plan`, `apply`). Invoking `repo` without a subcommand SHALL behave exactly like `repo ls`. `repo --help` SHALL list every subcommand and global option. The `settings` subcommands SHALL NOT resolve the repository root, discover local repositories or run Git.

#### Scenario: Bare invocation lists repositories
- **GIVEN** a root containing two repositories
- **WHEN** the user runs `repo --root <root>` and then `repo --root <root> ls`
- **THEN** both invocations exit 0 and produce byte-identical stdout

#### Scenario: Help output
- **WHEN** the user runs `repo --help`
- **THEN** it exits 0 and describes `ls`, `status`, `clone`, `pull`, `settings`, `--root` and `--layout`

#### Scenario: Unknown subcommand
- **WHEN** the user runs `repo frobnicate`
- **THEN** it exits 2 with a usage error on stderr and nothing on stdout

#### Scenario: Settings ignore the local root
- **GIVEN** `REPO_HOME` names a directory that does not exist and the current directory is not a Git repository
- **WHEN** the user runs `repo settings plan --help`, or a settings command with a stubbed GitHub client
- **THEN** no root error is raised and no Git process is started

### Requirement: Exit status conventions
Every `repo` subcommand SHALL exit 0 on success (including policy-based skips), 1 when a Git operation, repository inspection, clone or GitHub operation fails, 2 when the invocation or configuration is invalid before any repository is touched, and 130 when interrupted. `repo settings audit` SHALL additionally exit 3 when it finds drift or cannot verify compliance and no operation failed. Diagnostics SHALL go to stderr and never contain a Python traceback for expected failures.

#### Scenario: Invalid layout value
- **WHEN** the user runs `repo --layout nested ls`
- **THEN** it exits 2 and the error lists `auto`, `flat` and `hierarchical`

#### Scenario: Git missing for a Git-backed subcommand
- **GIVEN** no `git` executable on `PATH`
- **WHEN** the user runs `repo status`
- **THEN** it exits 1 with a message that Git could not be found and no traceback

#### Scenario: Existing commands never exit 3
- **WHEN** any of `ls`, `status`, `clone` or `pull` runs
- **THEN** its exit status is one of 0, 1, 2 or 130

### Requirement: Git availability for Git-backed subcommands
`repo status`, `repo clone` and `repo pull` SHALL require Git 2.36 or newer and fail with exit status 1 before inspecting any repository otherwise. `repo ls` SHALL NOT require Git.

#### Scenario: Old Git version
- **GIVEN** Git reports version `2.35.1`
- **WHEN** the user runs `repo pull --dry-run`
- **THEN** it exits 1 stating that Git 2.36 or newer is required

#### Scenario: Listing without Git
- **GIVEN** no `git` executable on `PATH` and a root containing one repository
- **WHEN** the user runs `repo ls`
- **THEN** it prints the repository path and exits 0

### Requirement: Repository root precedence
The repository root SHALL be, in order of precedence, the global `--root` option, the `REPO_HOME` environment variable if set and non-empty, or `~/code`. It SHALL be resolved each time the command runs, and the command SHALL NOT modify environment variables or shell startup files.

#### Scenario: Explicit option wins
- **GIVEN** `REPO_HOME` names directory A
- **WHEN** the user runs `repo --root B ls`
- **THEN** only repositories under B are listed

#### Scenario: Environment variable used
- **GIVEN** `REPO_HOME` names directory A and no `--root` is given
- **WHEN** the user runs `repo ls`
- **THEN** repositories under A are listed

#### Scenario: Default root
- **GIVEN** `REPO_HOME` is unset or empty and `HOME` is a temporary directory containing `code/`
- **WHEN** the user runs `repo ls`
- **THEN** repositories under `$HOME/code` are listed

### Requirement: Root path interpretation
A leading `~` in the root SHALL be expanded to the user's home directory, relative roots SHALL be resolved against the current directory, and the resolved absolute root SHALL be used for all output. Paths containing spaces and non-ASCII characters SHALL be supported.

#### Scenario: Tilde in REPO_HOME
- **GIVEN** `REPO_HOME` is the literal string `~/my code` and `$HOME/my code` contains a repository
- **WHEN** the user runs `repo ls`
- **THEN** the repository's absolute path under `$HOME/my code` is printed

#### Scenario: Relative root
- **GIVEN** the current directory contains `projects/` with a repository `café`
- **WHEN** the user runs `repo --root projects ls`
- **THEN** the printed path is the absolute path ending in `projects/café`

### Requirement: Invalid roots are reported
If the root does not exist, is not a directory, or cannot be read, the command SHALL exit 2 with a message naming the resolved path, the source of the setting (`--root`, `REPO_HOME` or default) and how to fix it. No subcommand SHALL create the root directory.

#### Scenario: Missing root
- **WHEN** the user runs `repo --root /nonexistent/place ls`
- **THEN** it exits 2, names `/nonexistent/place` and `--root`, and the directory is not created

#### Scenario: Clone does not create a missing root
- **WHEN** the user runs `repo --root <missing dir> clone https://github.com/codespider/dev-utils.git`
- **THEN** it exits 2, the directory is not created and Git is not run

#### Scenario: Root is a file
- **GIVEN** `REPO_HOME` names a regular file
- **WHEN** the user runs `repo ls`
- **THEN** it exits 2 and the message names `REPO_HOME`

### Requirement: Root must not be a repository
If the resolved root is itself a Git working tree, every subcommand SHALL exit 2 explaining that the root must be the directory that contains repositories.

#### Scenario: Root points at a checkout
- **WHEN** the user runs `repo --root <a working tree> ls`
- **THEN** it exits 2 with that explanation and prints nothing on stdout

### Requirement: Layout selection
The global `--layout` option SHALL accept `auto` (default), `flat` and `hierarchical`. For discovery, `flat` SHALL report working trees that are direct children of the root, `hierarchical` SHALL report working trees at depth 3 to 5, and `auto` SHALL report working trees at any depth from 1 to 5.

#### Scenario: Mixed tree under each layout
- **GIVEN** a root with `dev-utils/` (flat), `github.com/codespider/scripts/` and `gitlab.com/group/sub/project/` (hierarchical)
- **WHEN** the user runs `repo ls` with `--layout auto`, `flat` and `hierarchical`
- **THEN** `auto` lists all three, `flat` lists only `dev-utils`, and `hierarchical` lists only the two hierarchical repositories

#### Scenario: Existing directories are not moved
- **WHEN** any subcommand runs under any layout
- **THEN** no existing directory under the root is renamed, moved or deleted

### Requirement: Working tree recognition
A directory SHALL be recognised as a repository only if it contains an entry named exactly `.git` that is either a directory containing `HEAD` and either `objects/` or `commondir`, or a file whose `gitdir:` line points to an existing directory containing `HEAD`. Bare repositories and directories merely named `*.git` SHALL NOT be reported.

#### Scenario: Ordinary clone and linked worktree
- **GIVEN** a clone and a linked worktree of it (whose `.git` is a file) directly under the root
- **WHEN** the user runs `repo ls`
- **THEN** both paths are listed

#### Scenario: Bare repository excluded
- **GIVEN** a bare repository `mirror.git/` under the root
- **WHEN** the user runs `repo ls`
- **THEN** it is not listed and discovery does not descend into it

#### Scenario: Look-alike directories excluded
- **GIVEN** a directory `notes.git/` that is not a repository, and a directory containing a `.git` file whose `gitdir:` target is missing
- **WHEN** the user runs `repo ls`
- **THEN** neither is listed, and a warning naming the broken `.git` file is written to stderr

### Requirement: Bounded discovery traversal
Discovery SHALL NOT descend into a recognised working tree, a bare repository, a directory deeper than depth 5, a hidden directory (name starting with `.`), a Python virtual environment (contains `pyvenv.cfg`), or a directory named `node_modules`, `__pycache__`, `site-packages` or `bower_components`. Discovery SHALL perform no network access and run no Git process.

#### Scenario: Nested repositories inside a checkout are not reported
- **GIVEN** a repository that contains a nested repository and a submodule checkout
- **WHEN** the user runs `repo ls`
- **THEN** only the outer repository is listed

#### Scenario: Dependency directories are pruned
- **GIVEN** a non-repository directory `scratch/` containing `node_modules/pkg/.git/` and `.cache/x/.git/`
- **WHEN** the user runs `repo ls`
- **THEN** neither is listed

### Requirement: Symlinks and duplicates
Discovery SHALL NOT descend through symbolic links to directories. A symbolic link whose target is a working tree SHALL be reported under its own path. Each working tree SHALL be reported at most once: when several paths resolve to the same directory, the non-symlink path, or else the first in sort order, SHALL be reported.

#### Scenario: Symlink loop
- **GIVEN** a directory under the root containing a symbolic link to the root itself
- **WHEN** the user runs `repo ls`
- **THEN** it terminates, lists each repository once and exits 0

#### Scenario: Symlinked repository alias
- **GIVEN** repository `real/` under the root and symbolic link `alias -> real`
- **WHEN** the user runs `repo ls`
- **THEN** only the path ending in `real` is listed

### Requirement: Unreadable directories
A directory below the root that cannot be read SHALL be skipped with a warning on stderr naming it, and discovery SHALL continue. Such warnings alone SHALL NOT change the exit status.

#### Scenario: Permission denied below the root
- **GIVEN** a readable root containing a repository and a directory with mode `000`
- **WHEN** the user runs `repo ls`
- **THEN** the repository is listed on stdout, a warning naming the unreadable directory is on stderr, and the exit status is 0

### Requirement: Deterministic ordering
Repositories SHALL be ordered by their path relative to the root, compared component by component using case-folded text with the original text as a tie-breaker, independent of filesystem enumeration order and locale.

#### Scenario: Stable order
- **GIVEN** repositories `beta`, `Alpha`, `alpha-2` and `github.com/x/zeta` created in random order
- **WHEN** the user runs `repo ls` twice
- **THEN** both outputs are identical and ordered `Alpha`, `alpha-2`, `beta`, `github.com/x/zeta`

### Requirement: Listing output contract
`repo ls` SHALL write one absolute repository path per line to stdout, with no header, decoration, colour escape sequences or progress text, and SHALL write all diagnostics to stderr. A path containing a newline SHALL be omitted with a stderr warning unless NUL-separated output is requested.

#### Scenario: Pipeline-safe output
- **GIVEN** repositories `my repo` and `dev-utils` under the root
- **WHEN** `repo ls` is run with stdout redirected to a file
- **THEN** the file contains exactly two lines, each an absolute path, with no escape sequences

### Requirement: NUL-separated listing
`repo ls --null` (short form `-0`) SHALL terminate each path with a NUL byte instead of a newline and SHALL include paths containing newlines.

#### Scenario: Null output
- **GIVEN** repositories `a` and `b` under the root
- **WHEN** the user runs `repo ls --null`
- **THEN** stdout is `<root>/a\0<root>/b\0`

### Requirement: Empty root listing
A valid root containing no repositories SHALL produce empty stdout, a one-line notice on stderr, and exit status 0.

#### Scenario: Empty directory
- **WHEN** the user runs `repo --root <empty dir> ls`
- **THEN** stdout is empty, stderr says no repositories were found under that root, and the exit status is 0

### Requirement: Read-only listing and status
`repo ls` and `repo status` SHALL NOT create, modify or delete any file, directory, Git reference, index or configuration, and SHALL NOT access the network.

#### Scenario: Snapshot before and after
- **GIVEN** a root with clean, dirty and diverged repositories
- **WHEN** `repo ls` and `repo status` are run
- **THEN** a snapshot of every file's content and modification time, every ref, and every index under the root is identical before and after

### Requirement: Supported clone URL forms
`repo clone` SHALL accept `https://[user@]host[:port]/<namespace>/<name>[.git][/]`, `ssh://[user@]host[:port]/<namespace>/<name>[.git]` and scp-like `[user@]host:<namespace>/<name>[.git]`, where `<namespace>` is one to three path segments. The parsed host SHALL be lower-cased; the user, port and a single trailing `.git` SHALL NOT be part of the destination.

#### Scenario: Legacy forms keep their mapping
- **WHEN** the URLs `git@github.com:codespider/Dockerfiles.git`, `https://github.com/codespider/Dockerfiles.git` and `https://codespider@github.com/codespider/Dockerfiles.git` are parsed
- **THEN** each yields host `github.com`, namespace `codespider`, name `Dockerfiles`

#### Scenario: Additional forms
- **WHEN** `https://github.com/codespider/dev-utils`, `ssh://git@github.com/codespider/dev-utils.git` and `ssh://git@git.example.com:2222/team/dev-utils.git` are parsed
- **THEN** each yields name `dev-utils`, and the last yields host `git.example.com` and namespace `team`

#### Scenario: Nested groups
- **WHEN** `https://gitlab.com/group/sub/team/project.git` is parsed
- **THEN** it yields namespace `group/sub/team` and name `project`

### Requirement: Rejected clone URLs
Before any filesystem change or Git process, `repo clone` SHALL exit 2 for: an argument starting with `-`; schemes other than `https` and `ssh` (including `http`, `git`, `file` and `ext`); a password in the URL; a query or fragment; an invalid host; a namespace deeper than three segments; or any path segment that is empty, `.`, `..`, starts with `-` or `~`, or contains `%`, `\` or control characters.

#### Scenario: Path traversal
- **WHEN** the user runs `repo clone https://github.com/../../etc/x.git`
- **THEN** it exits 2, nothing is created, and Git is not run

#### Scenario: Option-like argument
- **WHEN** the user runs `repo clone -- --upload-pack=touch_pwned`
- **THEN** it exits 2, no file named `touch_pwned` exists anywhere, and Git is not run

#### Scenario: Embedded password
- **WHEN** the user runs `repo clone https://user:s3cret@github.com/a/b.git`
- **THEN** it exits 2, the message recommends a Git credential helper, and `s3cret` does not appear in any output

#### Scenario: Unsupported scheme
- **WHEN** the user runs `repo clone http://example.com/a/b.git` or `repo clone file:///tmp/x.git`
- **THEN** it exits 2 naming the supported forms

### Requirement: Clone destination by layout
With `--layout flat` or `auto` (default), the destination SHALL be `<root>/<name>`. With `--layout hierarchical`, it SHALL be `<root>/<host>/<namespace>/<name>`, and a URL without a namespace SHALL be rejected with exit 2. The layout SHALL never change implicitly. A cloned repository SHALL be listed by `repo ls` under the same layout and under `auto`.

#### Scenario: Default flat destination
- **WHEN** the user runs `repo clone git@github.com:codespider/dev-utils.git` or `repo --layout auto clone …` with the same URL
- **THEN** the repository is cloned to `<root>/dev-utils`

#### Scenario: Explicit flat destination
- **WHEN** the user runs `repo --layout flat clone https://github.com/codespider/dev-utils`
- **THEN** the repository is cloned to `<root>/dev-utils`

#### Scenario: Hierarchical destination
- **WHEN** the user runs `repo --layout hierarchical clone https://gitlab.com/group/sub/project.git`
- **THEN** the repository is cloned to `<root>/gitlab.com/group/sub/project`

#### Scenario: Namespace-less URL in hierarchical layout
- **WHEN** the user runs `repo --layout hierarchical clone git@git.example.com:project.git`
- **THEN** it exits 2 and nothing is created

#### Scenario: Clone then list
- **WHEN** a repository is cloned with either layout
- **THEN** `repo ls` with `--layout auto` lists its destination

### Requirement: Clone destination confinement
The destination SHALL be rejected with exit 1 if any existing path component below the root is not a directory, is a symbolic link whose target lies outside the root, or is itself a Git working tree, or if the fully resolved destination would lie outside the resolved root.

#### Scenario: Symlink escaping the root
- **GIVEN** `<root>/github.com` is a symbolic link to a directory outside the root
- **WHEN** the user clones a `github.com` URL with `--layout hierarchical`
- **THEN** it exits 1 naming the link, and nothing is created outside or inside the root

#### Scenario: Destination inside an existing checkout
- **GIVEN** `<root>/github.com` is itself a Git working tree
- **WHEN** the user clones a `github.com` URL with `--layout hierarchical`
- **THEN** it exits 1 and nothing is created

### Requirement: Clone never overwrites
If the destination path already exists in any form (directory, file, or symbolic link, including a dangling one), `repo clone` SHALL exit 1 naming the existing path without running Git and without changing it; for a flat destination the message SHALL suggest `--layout hierarchical`. The destination SHALL be reserved atomically before Git runs, so a path created concurrently by another process is never replaced.

#### Scenario: Existing repository at destination
- **GIVEN** the destination already contains a repository with uncommitted work
- **WHEN** the user clones the same URL
- **THEN** it exits 1 and the existing repository's files and refs are unchanged

#### Scenario: Flat collision
- **GIVEN** `<root>/dev-utils` already exists
- **WHEN** the user runs `repo clone https://github.com/other/dev-utils.git`
- **THEN** it exits 1, names `<root>/dev-utils`, suggests `--layout hierarchical`, and does not clone anywhere else

#### Scenario: Existing empty directory at destination
- **GIVEN** the destination is an existing empty directory
- **WHEN** the user clones
- **THEN** it exits 1 and the directory is unchanged

#### Scenario: Destination created concurrently
- **GIVEN** a test hook that creates the destination as an empty directory after validation but before reservation
- **WHEN** the user clones
- **THEN** it exits 1, that directory is unchanged, and no staging directory remains

### Requirement: Clone execution safety
The clone SHALL run Git directly with an argument list and no shell, pass the URL after an end-of-options marker, rely on Git's existing authentication, not initialise or update submodules, and not write credentials or any configuration of its own.

#### Scenario: Shell metacharacters are inert
- **GIVEN** a local test remote reachable as `https://git.example.test/team/proj$(touch pwned).git` through a URL rewrite in the isolated Git configuration
- **WHEN** the user clones it
- **THEN** no file named `pwned` is created anywhere

#### Scenario: Submodules not initialised
- **GIVEN** a remote whose default branch contains a submodule, and `submodule.recurse=true` in the user's Git configuration
- **WHEN** the user clones it
- **THEN** the submodule directory is empty

#### Scenario: No credential configuration written
- **WHEN** a clone succeeds
- **THEN** the new repository's local configuration contains no `credential.` keys and the user's global configuration is unchanged

### Requirement: Clone failure handling
When Git fails or times out, `repo clone` SHALL exit 1 with Git's diagnostic (credentials redacted), and SHALL remove only the temporary directory it created for the clone and any parent directories it created in this run that are still empty. It SHALL NOT remove anything that existed before the run.

#### Scenario: Unreachable remote
- **GIVEN** a URL rewritten to a nonexistent local path, and `<root>/example.test` does not exist
- **WHEN** the user clones it with `--layout hierarchical`
- **THEN** it exits 1 with Git's error, and `<root>/example.test` does not exist afterwards

#### Scenario: Pre-existing parent preserved
- **GIVEN** `<root>/example.test/team/` already exists and contains a file
- **WHEN** a hierarchical clone into `<root>/example.test/team/proj` fails
- **THEN** `<root>/example.test/team/` and its file still exist and no partial `proj` remains

#### Scenario: Clone timeout
- **GIVEN** a Git transport that never completes and a shortened clone timeout
- **WHEN** the user clones
- **THEN** it exits 1 reporting a timeout, and no partial clone remains

### Requirement: Clone output
On success, `repo clone` SHALL print only the absolute destination path on stdout and exit 0; progress and informational messages SHALL go to stderr with any URL user information masked.

#### Scenario: Use in command substitution
- **WHEN** the user runs `cd "$(repo clone git@github.com:codespider/dev-utils.git)"` against a test remote
- **THEN** the shell changes into the new repository

#### Scenario: Username masked in messages
- **WHEN** the user clones `https://codespider@git.example.test/team/proj.git` and Git fails
- **THEN** stderr shows `https://***@git.example.test/...` and not `codespider@`

### Requirement: Status report
`repo status` SHALL print a plain-text table with one row per discovered repository showing its path relative to the root, current branch, working-tree state and tracking state, followed by a summary line and a note that tracking information reflects the last fetch and nothing was fetched.

#### Scenario: Table layout
- **GIVEN** repositories `dev-utils` (clean, up to date) and `inference-lab` (modified, ahead 2)
- **WHEN** the user runs `repo status`
- **THEN** stdout has a header with `Repository`, `Branch`, `State`, `Tracking`, rows for both, a summary counting 2 repositories, and no colour escape sequences

### Requirement: Status working-tree state
The State column SHALL show the first applicable of: the in-progress operation (`rebasing`, `applying` for `git am`, `merging`, `cherry-picking`, `reverting`, `bisecting`), `conflicted`, `modified` (staged or unstaged changes to tracked files), `untracked` (only untracked files), or `clean`. Detection SHALL ignore user settings that hide untracked files.

#### Scenario: Staged, unstaged and untracked changes
- **GIVEN** three repositories with respectively a staged change, an unstaged change, and only an untracked file, and `status.showUntrackedFiles=no` in the user's configuration
- **WHEN** the user runs `repo status`
- **THEN** their states are `modified`, `modified` and `untracked`

#### Scenario: Rebase in progress
- **GIVEN** a repository stopped in the middle of a rebase
- **WHEN** the user runs `repo status`
- **THEN** its state is `rebasing`

### Requirement: Status tracking state
The Tracking column SHALL show, from local data only: `up-to-date`, `ahead N`, `behind N`, `ahead N, behind M`, `no upstream`, `upstream gone` (configured but its remote-tracking ref is missing), `detached` (Branch shows `(detached)`), or `no commits` for an unborn branch. It SHALL use the branch's configured upstream on whatever remote it names.

#### Scenario: Tracking states
- **GIVEN** repositories that are ahead 2, behind 3, diverged (ahead 1, behind 1), without upstream, with a deleted upstream ref, detached, and freshly initialised without commits
- **WHEN** the user runs `repo status`
- **THEN** their Tracking values are `ahead 2`, `behind 3`, `ahead 1, behind 1`, `no upstream`, `upstream gone`, `detached` and `no commits`

#### Scenario: Upstream on a non-origin remote
- **GIVEN** a repository with remotes `origin` and `upstream` whose current branch tracks `upstream/main` and is behind it by 1
- **WHEN** the user runs `repo status`
- **THEN** its Tracking value is `behind 1`

### Requirement: Status inspection errors
A repository that cannot be inspected SHALL appear with State `error`, its redacted Git diagnostic SHALL be written to stderr, the remaining repositories SHALL still be reported, and the exit status SHALL be 1.

#### Scenario: One corrupt repository
- **GIVEN** three repositories, one of which has a corrupt `HEAD`
- **WHEN** the user runs `repo status`
- **THEN** all three rows are printed, the corrupt one shows `error`, and the exit status is 1

### Requirement: Pull eligibility
`repo pull` SHALL update a repository only if all hold: it is a working tree with an attached HEAD; its remote-tracking `<remote>/HEAD` names the remote's default branch; the current branch has that name and its configured upstream is that branch on that remote; the upstream ref exists locally; the tree is clean including untracked files; and no merge, rebase, cherry-pick, revert or bisect is in progress. Others SHALL be skipped with a reason.

#### Scenario: Default branches with any name and remote
- **GIVEN** repositories on `main` tracking `origin/main`, on `master` tracking `origin/master`, and on `trunk` tracking `upstream/trunk` (each matching its remote's HEAD), all clean
- **WHEN** the user runs `repo pull --dry-run`
- **THEN** all three are reported eligible

#### Scenario: Skip reasons
- **GIVEN** repositories that are on a feature branch, detached, dirty, have only an untracked file, have no upstream, have an unknown remote default branch, are mid-merge, or have no commits
- **WHEN** the user runs `repo pull --dry-run`
- **THEN** each is reported `SKIPPED` with a reason naming its condition and the exit status is 0

#### Scenario: Other local branches do not matter
- **GIVEN** a clean repository on `main` tracking `origin/main` that also has local branches `feature/a` and `old`
- **WHEN** the user runs `repo pull --dry-run`
- **THEN** it is reported eligible

### Requirement: Dry-run is local only
`repo pull --dry-run` SHALL evaluate eligibility from local state only, SHALL NOT fetch, prune or access the network, SHALL NOT modify any file, ref, index or configuration, and SHALL label repositories `ELIGIBLE`, `SKIPPED` or `FAILED` without claiming that a fast-forward is possible.

#### Scenario: Nothing changes
- **GIVEN** eligible and ineligible repositories whose remotes are unreachable
- **WHEN** the user runs `repo pull --dry-run`
- **THEN** it exits 0, every repository snapshot is unchanged, and the summary states that nothing was fetched and that eligible repositories are updated only if a fast-forward turns out to be possible

### Requirement: Scoped fetch during pull
For each eligible repository, `repo pull` SHALL fetch only the upstream branch into its own remote-tracking ref, SHALL NOT update any other ref (including tags, other remote-tracking refs and local branches) regardless of the remote's configured refspecs, tag options or user settings such as `fetch.prune`, and SHALL NOT recurse into submodules.

#### Scenario: Prune configuration ignored
- **GIVEN** an eligible repository with `fetch.prune=true` whose remote has deleted branch `old`
- **WHEN** the user runs `repo pull`
- **THEN** `refs/remotes/origin/old` still exists afterwards

#### Scenario: Only the upstream ref changes
- **GIVEN** an eligible repository whose remote has new commits on `main` and `feature`, and a new tag
- **WHEN** the user runs `repo pull`
- **THEN** among all refs, only `refs/remotes/origin/main` and the checked-out branch changed

#### Scenario: Other remotes untouched
- **GIVEN** an eligible repository tracking `origin` that also has an unreachable remote `fork`
- **WHEN** the user runs `repo pull`
- **THEN** the repository is updated and `refs/remotes/fork/*` is unchanged

#### Scenario: Unsafe configured refspec
- **GIVEN** an eligible-looking repository whose remote has an additional fetch refspec `+refs/heads/*:refs/heads/*`
- **WHEN** the user runs `repo pull`
- **THEN** no local branch other than through the fast-forward is changed, and refs outside `refs/remotes/origin/main` are unchanged

### Requirement: Unsafe remote configurations fail closed
A repository whose upstream remote is configured as a mirror, or whose configured fetch refspecs do not map the upstream branch to `refs/remotes/<remote>/<branch>`, SHALL be skipped before any network access with a reason naming the configuration.

#### Scenario: Mirror remote
- **GIVEN** a repository whose upstream remote has `remote.origin.mirror=true`
- **WHEN** the user runs `repo pull` or `repo pull --dry-run`
- **THEN** it is `SKIPPED` naming the mirror configuration and no Git network command is run for it

#### Scenario: Non-standard tracking destination
- **GIVEN** a repository whose remote fetch refspec maps branches to `refs/custom/*`
- **WHEN** the user runs `repo pull --dry-run`
- **THEN** it is `SKIPPED` with a reason about the fetch refspec

### Requirement: Remote default branch is verified before updating
Before fetching, `repo pull` (not `--dry-run`) SHALL query the remote's current default branch. If it differs from the locally cached `<remote>/HEAD`, or the remote reports none, the repository SHALL be `SKIPPED` with a reason naming both branches and the remedy `git remote set-head <remote> --auto`. Query failures SHALL make it `FAILED`. The cached `<remote>/HEAD` SHALL NOT be modified.

#### Scenario: Remote default changed after clone
- **GIVEN** a clean repository on `master` whose cached `origin/HEAD` is `master`, and the remote's default branch has since been changed to `main`
- **WHEN** the user runs `repo pull`
- **THEN** it is `SKIPPED` naming `master` and `main`, HEAD is unchanged, and `refs/remotes/origin/HEAD` still points to `origin/master`

#### Scenario: Cached HEAD points to an obsolete branch
- **GIVEN** a repository whose cached `origin/HEAD` points to `origin/old-default`, which the remote no longer has
- **WHEN** the user runs `repo pull`
- **THEN** it is not updated and the reason names the obsolete branch

#### Scenario: Verification failure
- **GIVEN** an eligible repository whose remote is unreachable
- **WHEN** the user runs `repo pull`
- **THEN** it is `FAILED` with a redacted reason, no fetch is attempted for it, and the other repositories are processed

#### Scenario: Dry-run does not verify
- **WHEN** the user runs `repo pull --dry-run`
- **THEN** no remote is queried

### Requirement: Revalidation before update
After fetching and immediately before changing the working tree, `repo pull` SHALL re-check that HEAD is on the same branch at the same commit, the upstream configuration and the remote's URL and existence are unchanged, the tree is still clean including untracked files, and no operation is in progress. Any difference SHALL leave the repository untouched and report it `FAILED`.

#### Scenario: Change during fetch
- **GIVEN** a test hook that creates an untracked file in an eligible repository after its fetch completes
- **WHEN** the user runs `repo pull`
- **THEN** that repository is reported `FAILED` as changed during update, its HEAD is unchanged, and the exit status is 1

#### Scenario: Remote removed or reconfigured during execution
- **GIVEN** a test hook that removes the remote, or changes its URL, after the default-branch verification
- **WHEN** the user runs `repo pull`
- **THEN** that repository is `FAILED`, its HEAD and working tree are unchanged, and the other repositories are processed

### Requirement: Fast-forward-only update
An eligible repository SHALL be reported `UNCHANGED` when HEAD equals the fetched upstream, `UNCHANGED` with the ahead count when HEAD is ahead of it, `UPDATED` after a successful fast-forward to the fetched upstream commit, and `FAILED` when histories have diverged. Updating SHALL only fast-forward, regardless of user settings such as `pull.rebase`, `merge.ff`, `merge.autoStash` or `submodule.recurse`.

#### Scenario: Fast-forward
- **GIVEN** an eligible repository behind its upstream by 2 commits
- **WHEN** the user runs `repo pull`
- **THEN** it is `UPDATED`, HEAD equals the upstream commit and no merge commit exists

#### Scenario: Local commits ahead
- **GIVEN** an eligible repository with 1 unpushed commit and nothing new upstream
- **WHEN** the user runs `repo pull`
- **THEN** it is `UNCHANGED` with a note that it is ahead by 1, and HEAD is unchanged

#### Scenario: Diverged history with merge-friendly configuration
- **GIVEN** an eligible repository diverged from its upstream, with `pull.rebase=true`, `merge.ff=false` and `merge.autoStash=true` configured
- **WHEN** the user runs `repo pull`
- **THEN** it is `FAILED` as diverged, HEAD and the working tree are unchanged, no merge commit or rebase occurred, and the exit status is 1

### Requirement: Ignored files are never overwritten
A fast-forward SHALL NOT overwrite or remove a locally ignored file. If an incoming commit adds a tracked file at the path of an ignored local file, the repository SHALL be `FAILED`, with HEAD, the working tree and the ignored file unchanged.

#### Scenario: Incoming tracked file collides with ignored file
- **GIVEN** an eligible repository ignoring `local.env`, containing a local `local.env`, whose upstream adds a tracked `local.env` with different content
- **WHEN** the user runs `repo pull`
- **THEN** it is `FAILED`, the local `local.env` content is unchanged, and HEAD is unchanged

### Requirement: Repository hooks are preserved
`repo pull` SHALL NOT disable or override repository Git hooks; hooks that Git runs for a fast-forward merge SHALL run as with plain Git. The repository organizer guide (`docs/repo.md`) SHALL state that bulk updates can run repository hooks and should only be used on trusted repositories.

#### Scenario: Post-merge hook runs
- **GIVEN** an eligible repository with an executable `post-merge` hook that writes a marker file outside the repository
- **WHEN** the user runs `repo pull` and the repository is fast-forwarded
- **THEN** the marker file exists

#### Scenario: Hook warning is documented
- **WHEN** `docs/repo.md` is read
- **THEN** it states that `repo pull` can run repository hooks and should be used only on trusted repositories

### Requirement: Pull never performs destructive or unrelated operations
`repo pull` SHALL NOT rebase, create merge commits, resolve conflicts, switch or create branches, stash, reset, delete branches, clean untracked files, initialise or update submodules, push, change remote HEAD symrefs, or write Git configuration including credential settings.

#### Scenario: Git subcommand allow-list
- **GIVEN** a batch containing eligible, ineligible, ahead and diverged repositories
- **WHEN** `repo pull` runs with every Git invocation recorded
- **THEN** the subcommands used are a subset of `version`, `rev-parse`, `symbolic-ref`, `for-each-ref`, `config` (read-only), `status`, `merge-base`, `rev-list`, `ls-remote`, `fetch` and `merge --ff-only --no-overwrite-ignore`

#### Scenario: Feature branches unchanged
- **GIVEN** an eligible repository with local branches `feature/a` and `feature/b`
- **WHEN** the user runs `repo pull`
- **THEN** those branches point to the same commits as before

### Requirement: Batch isolation
Each repository SHALL be processed sequentially with Git run in that repository's directory, without changing the process working directory. A failure, timeout or authentication error in one repository SHALL be reported and SHALL NOT prevent processing or reporting of the others.

#### Scenario: Partial failure
- **GIVEN** four eligible repositories where the second has an unreachable remote and the third fails SSH authentication through a local stub
- **WHEN** the user runs `repo pull`
- **THEN** the first and fourth are updated, the second and third are `FAILED` with redacted reasons, and the exit status is 1

#### Scenario: Fetch timeout
- **GIVEN** a repository whose transport hangs and a shortened network timeout
- **WHEN** the user runs `repo pull`
- **THEN** it is `FAILED` as timed out and the following repositories are still processed

### Requirement: Pull report and exit status
`repo pull` SHALL print one line per repository on stdout with label `UPDATED`, `UNCHANGED`, `SKIPPED` or `FAILED`, the path relative to the root and a reason where applicable, then `Summary: N updated, N unchanged, N skipped, N failed`. It SHALL exit 1 if any repository failed and 0 otherwise.

#### Scenario: Mixed outcome
- **GIVEN** one repository each that is updated, unchanged, dirty, without upstream and diverged
- **WHEN** the user runs `repo pull`
- **THEN** the lines are labelled accordingly, the summary reads `Summary: 1 updated, 1 unchanged, 2 skipped, 1 failed`, and the exit status is 1

#### Scenario: Only skips
- **GIVEN** repositories that are all skipped by policy
- **WHEN** the user runs `repo pull`
- **THEN** the exit status is 0

### Requirement: Updates report original and resulting commits
Every `UPDATED` line SHALL include the full original and resulting commit IDs (`<old>..<new>`) and the number of commits, so that the previous state can be restored manually without relying on the reflog. No automatic rollback SHALL be performed.

#### Scenario: Commit IDs in the report
- **GIVEN** an eligible repository at commit A whose upstream is at commit C, two commits ahead of A
- **WHEN** the user runs `repo pull`
- **THEN** its line contains `A..C` with both full 40-character IDs and `2 commits`, and HEAD equals C

### Requirement: Interruption
On interruption (SIGINT), `repo pull` SHALL start no further Git command once the in-flight one has ended or been terminated, label the in-flight repository `INTERRUPTED`, not start further repositories, print the report for completed repositories with the number not processed, and exit 130.

#### Scenario: Interrupt mid-batch
- **GIVEN** three eligible repositories and an interruption raised while the second is being fetched
- **WHEN** the user runs `repo pull`
- **THEN** the first is reported, the second is `INTERRUPTED` with HEAD unchanged, the third is not touched, the summary mentions 1 not processed, and the exit status is 130

### Requirement: Documented shell navigation
The repository organizer guide (`docs/repo.md`) SHALL document an opt-in `rcd` shell function for Bash and Zsh, between the markers `<!-- rcd:begin -->` and `<!-- rcd:end -->`. The function SHALL select a path from `repo ls` with fzf and change the caller's directory, quoting the path, leaving the directory unchanged on cancellation or empty input, and printing a clear message when fzf is missing. No file outside the installation SHALL be modified to install it.

#### Scenario: Documented function behaviour
- **GIVEN** the documented function sourced in Bash and in Zsh with a stub `fzf` on `PATH`
- **WHEN** the stub selects a repository path containing a space, then exits 130 (cancel), then `fzf` is removed from `PATH`
- **THEN** the shell changes into the selected path, then stays in that directory, then prints that fzf is required and returns non-zero

### Requirement: Single documented copy of the shell function
The `rcd` function SHALL appear in exactly one documentation file, so that the tested text is the text users copy.

#### Scenario: Single copy of the function
- **WHEN** `README.md` and `docs/*.md` are searched for `<!-- rcd:begin -->`
- **THEN** exactly one file, `docs/repo.md`, contains it, and the README links to that section instead of repeating the function
