# Repository settings: `repo settings`

[← Back to the README](../README.md)

`repo settings` audits, plans and applies a small set of GitHub repository
settings across one or many repositories, through the GitHub CLI you already
use. There is no state file, no infrastructure tooling and no local clone: it
reads the current settings from GitHub, shows the difference and, only when you
ask, changes what differs.

## Quick start

```bash
gh auth login

repo settings audit owner/repository
repo settings plan owner/repository
repo settings apply owner/repository
```

- `audit` compares and exits 3 if anything differs (for CI). It never writes.
- `plan` shows the changes `apply` would make. It never writes.
- `apply` shows the plan, asks once, writes, then re-reads to verify.

**Default behaviour changed.** All three commands now use the installed
[default.toml](../src/repo_organizer/settings/default.toml) when no file is
specified. Preview with `plan` before running `apply`, especially in scripts
that use `--yes --all`. Use `--baseline-only` for the previous behaviour.

The default disables Wiki and Projects, enables automatic branch cleanup
and branch updates, and selects squash-only merges. It also checks branch
protection and security. Before applying, make sure every target has a
workflow reporting `CI result`. Otherwise a new ruleset can block merges.
Use a custom policy for projects that need different settings.

## Prerequisites

- dev-utils installed as described in the [README](../README.md#installation).
- The [GitHub CLI](https://cli.github.com/) (`gh`), version 2.48.0 or newer
  (the release that added `gh api --slurp`; developed against 2.108.0), logged
  in to github.com with `gh auth login`.
- To change a repository, administrative permission on it.

Only GitHub.com is supported. `repo settings` never reads or stores a token;
`gh` owns authentication. Run it from any directory: it needs no Git working
tree, no `REPO_HOME` and no local clone, and `--root` and `--layout` are
ignored.

## Choosing repositories

```bash
repo settings plan owner/one owner/two other-owner/three   # several, any owners
repo settings plan --owner owner one two                    # shorthand
repo settings plan --owner owner --all                      # all of an owner's
repo settings plan --all                                    # all of yours
repo settings plan --owner owner --all --exclude old --exclude owner/scratch
repo settings plan --owner owner --all --include-forks
```

- Selection is always explicit. Running without repositories or `--all` is an
  error; nothing defaults to "everything".
- Names are de-duplicated case-insensitively and processed in sorted order.
- A bare name needs `--owner`; `--owner a b/x` is rejected.
- `--all` selects the non-archived repositories **owned** by `--owner` (or by
  you). It never selects repositories you merely have access to through an
  organisation. Forks are skipped unless `--include-forks`. Another user's
  listing shows public repositories only.
- `--exclude` takes exact names (`name` or `owner/name`), only with `--all`.
- Every skipped repository is listed with its reason. An explicitly named
  archived repository is reported as skipped; an explicitly named fork is
  processed.

All arguments and the configuration file are validated before the first
request to GitHub.

## Built-in baseline

| Setting | Value | Why |
|---|---|---|
| `delete_branch_on_merge` | `true` | Cheap and reversible; removes a pull request's branch after merging and does not affect direct pushes |

Use `--baseline-only` to limit any command to this one setting. It cannot
be combined with `--config`. Neither option reads policy from the working
directory automatically.

## Configuration

`--config FILE` reads a [TOML](https://toml.io/) file. The file is never found
automatically, so a repository cannot supply its own. With a file, **only the
settings it names are managed**; add `baseline = true` to manage the built-in
baseline too.

Minimal:

```toml
version = 1

[repository]
has_wiki = false
```

Opinionated, for several repositories:

```toml
version = 1
baseline = true

[repository]
allow_squash_merge = true
allow_merge_commit = false
allow_rebase_merge = false
allow_update_branch = true
has_wiki = false
has_projects = false

[overrides."owner/awesome-python-talks".repository]
allow_merge_commit = true

[overrides."owner/inference-lab".repository]
has_projects = true
```

```bash
repo settings apply --owner owner --all --config settings.toml
```

Rules:

- `version = 1` is required. Unknown keys, wrong types, duplicate keys and
  invalid TOML are errors that name the key; nothing is sent to GitHub.
- An omitted setting is left alone. `false` is a real value.
- `[overrides."OWNER/REPO".repository]` changes single settings for one
  repository (matched case-insensitively) and inherits the rest.
- Overrides naming repositories you did not select produce a warning, not an
  error.
- At least one merge method (squash, merge, rebase) must stay enabled in the
  resulting state; a repository that would end with none fails without a
  write.

## Supported settings

All are booleans in `[repository]`: `delete_branch_on_merge`,
`allow_squash_merge`, `allow_merge_commit`, `allow_rebase_merge`,
`allow_auto_merge`, `allow_update_branch`, `has_issues`, `has_wiki` and
`has_projects`. `has_projects = true` is refused by GitHub for organisations
that disabled projects. `has_discussions` is not supported because GitHub's
repository update API does not accept it.

## Permissions and what `apply` does

Reading needs only the access to see the repository, so `audit` and `plan`
work on repositories you cannot change. They show whether each change can be
applied: `cannot apply: administrative permission is missing` (GitHub says you
are not an admin) or `could not be confirmed` (GitHub gave no permission
information). Changing needs administrative permission on the repository; with
the classic `repo` scope that `gh auth login` grants, your own repositories
report it. Fine-grained tokens have not been verified. `apply` never treats
missing permission information as permission.

GitHub shows merge-related settings only to people with write access. When a
managed setting is not reported it is listed as `not reported by GitHub`, is
never written, and never counts as compliant: a repository with no differences
but an unreported setting is `incomplete` ("Compliance could not be verified"),
`audit` exits 3 for it and `plan` reports it with exit 0. `apply` still applies
and verifies every readable difference, reports those as `applied`, lists the
unreported setting, and exits 1 because convergence cannot be verified.

Each repository is inspected under the name you selected. GitHub's answer is
accepted only if the name matches apart from letter case and, with `--all`, the
repository ID matches discovery. A rename, transfer, redirect or replacement
is reported as failed with both names and nothing is written; select the new
name explicitly if that is what you want. `--exclude` cannot be bypassed this
way.

`apply`:

1. resolves and validates targets and configuration;
2. reads every selected repository and prints one batch plan;
3. asks once (`--yes` skips the question; without a terminal and without
   `--yes` it exits 2 and changes nothing; declining exits 1);
4. for each repository, re-reads it and writes only if its GitHub ID, owner,
   your admin permission and the managed settings are still what the plan used,
   otherwise it skips that repository and says why;
5. sends a PATCH containing only the differing settings;
6. re-reads and checks the repository ID, owner/name and every new value.
   GitHub can briefly serve the old value after a successful write, so a value
   that is missing or not yet visible is re-read up to three more times, after
   0.5, 1 and 2 seconds, stopping at the first success. The write is never
   repeated. An identity change, a permission or authentication failure, a rate
   limit or a malformed response is not retried. If the value is still not
   confirmed the repository is `unverified` and the message gives the expected
   value, the last observed value (or that the setting was absent) and what the
   PATCH response itself reported.

Without protection, a changed repository normally takes four requests (read, re-read, write,
verify) and a compliant one takes one; this is guidance, not a guarantee.
Repositories are processed one after another, so there is no atomicity across
repositories: if one fails, the others still proceed and the summary reports
exactly what changed. Nothing is rolled back; run the command again to
converge. An authentication failure or an exhausted rate limit, during inspection or
writing, stops all further requests: nothing is prompted or written, the
planned changes and the rest are listed as `not-attempted`, and the exit status
is 1.

## Default branch protection

The packaged policy requires
squash merges, resolved conversations, linear history and an up-to-date
`CI result` from GitHub Actions. It also prevents deletion and force pushes.
First let the check run. A check that never reports can prevent every merge.
Review the enabled merge strategies before requiring squash.

```bash
repo settings audit --all
repo settings plan owner/repository
repo settings apply owner/repository
```

A minimal policy can protect branches without requiring CI.

```toml
version = 1
baseline = true

[protection]
mode = "auto"
prevent_deletion = true
prevent_force_push = true

[overrides."owner/exception".protection]
mode = "unmanaged"
```

Override fields individually. Arrays replace the global value. Omitting
`baseline` in a file leaves ordinary settings unmanaged unless listed.

| Mode | Behaviour |
|---|---|
| `auto` (default) | An upgrade-specific HTTP 403 reports unsupported and ordinary settings can still apply. |
| `required` | Unavailable protection blocks all writes for that repository and exits 1. |
| `unmanaged` | Skip ruleset requests entirely. |

Public repositories on Free can use rulesets. A private Free repository may
need an upgrade. Other permission failures remain errors. Creation needs
repository admin access and a token with administration write permission.

The tool lists rulesets including inherited ones and inspects a repository
branch ruleset by exact `name` (default `protect-default-branch`). Set the
name explicitly to inspect a differently named existing policy before
creating a second layer. Inherited rulesets and legacy protections remain
untouched. Rules apply to `~DEFAULT_BRANCH` only, with no exclusions or bypass
actors on creation. `enforcement` defaults to active on creation and can
also be disabled. Specify it explicitly to audit an existing policy's state.

Use `require_linear_history`, `require_pull_request`, `required_approvals`
(0 to 10), `require_conversation_resolution`, `allowed_merge_methods` and
`require_extra_approval_for_unattributed_changes` as needed. PR parameters
imply a PR rule. `required_checks` accepts names or inline tables with
`context` and optional `integration_id`. Extra existing checks are allowed.
An empty list adds nothing. `strict_status_checks` needs checks.

**Create-only safeguard.** Existing differences, conflicting scopes, duplicate
names and unreadable bypass actors block writes for that repository (exit 1).
Review the diff and edit existing rulesets in GitHub. Even interactive apply
cannot weaken an existing policy. No PUT or DELETE is sent. The JSON
`protection` object reports status, proposed changes, potential weakening,
notes and the proposed creation body. This extra field appears only when
protection is managed.

For a missing policy, apply rechecks repository identity, admin permission
and ruleset absence, then sends one POST and verifies by ID before any
ordinary settings PATCH. These operations are sequential and have no
automatic rollback. If verification fails, inspect GitHub before retrying.
The CLI does not change legacy protection or check run history.

## Security settings

The default policy asks GitHub to enable six features. A custom file
replaces the entire packaged policy. For example, this file limits a run
to security settings and leaves the repository and branch settings alone.

```toml
version = 1

[security]
mode = "auto"
secret_scanning = true
push_protection = true
dependabot_alerts = true
dependabot_security_updates = true
private_vulnerability_reporting = true
codeql = true

[overrides."owner/exception".security]
mode = "unmanaged"
```

- True requests enablement. False leaves a feature unmanaged and never disables it.
  Push protection requires secret scanning. Security updates require alerts.
  Omitted prerequisites are included automatically.
- `auto` reports unavailable features separately. For private repos, hidden
  scanning fields and unavailable CodeQL setup can mean a plan restriction
  or limited feature visibility. Private vulnerability reporting applies to
  public repositories. `required` blocks the repository if a feature is
  unavailable. `unmanaged` avoids security requests.
- Administration and security access may be required. An unexpected error
  fails the repository. Missing alerts on a confirmed admin's repository
  trigger an enable request. CodeQL default setup is left alone if existing
  CodeQL analysis is detected. An existing analysis is historical evidence,
  not a guarantee that an advanced workflow is still running.
- Enablement can trigger scans, consume Actions minutes and generate update
  PRs. Each feature is read back after writing. A pending asynchronous
  activation can exit 1. Audit again before reapplying.
- The JSON `security` object lists each requested feature and its state.
  Security operations occur after any ruleset creation and before the
  ordinary repository PATCH. There is no rollback of completed writes.

## JSON output

`--json` prints one document on stdout (sorted keys, no colour, no prompts);
warnings and prompts go to stderr. Each repository has `name`, `status`
(`compliant`, `incomplete`, `changes`, `applied`, `unverified`, `failed`, `blocked`,
`skipped`, `changed-since-plan`, `not-attempted`), `appliable`, `changes`
(`setting`, `from`, `to`), `skipped`, `unreadable` and `errors`, followed by `not_selected`
and a `summary`. Summary counts are mutually exclusive per repository status:
`compliant`, `changes_required`, `incomplete` (inspection could not see every
managed setting), `applied`, `unverified` (written but not confirmed by the
re-reads), `skipped` (including not-selected repositories) and `failed` (every
other failure). Exit status 1 applies to `unverified` and `failed` alike.

```bash
repo settings audit --owner owner --all --json
```

## Exit status

| Status | Meaning |
|---|---|
| 0 | Success: nothing failed (including a `plan` that found changes) |
| 1 | `apply` left a managed setting unreported by GitHub (readable changes are still applied); a repository failed, was blocked, unverified or changed since the plan; apply was declined; or `gh` or GitHub failed |
| 2 | Invalid arguments or configuration, or `apply` needed confirmation but had no terminal and no `--yes` |
| 3 | `audit` found drift or could not verify compliance, and nothing failed |
| 130 | Interrupted; the repositories already changed are listed |

## Troubleshooting

- **`gh` was not found / not logged in**: install the GitHub CLI and run
  `gh auth login`.
- **Not found**: GitHub also answers 404 for repositories your account cannot
  see.
- **Permission denied**: the account may not be an admin of the repository, or
  an organisation requires SSO authorisation for the token. The message says
  when the cause is uncertain.
- **Rate limit reached**: wait until the reset time shown; the run stopped.
- **`not reported by GitHub`**: you lack write access to that repository.

## Limitations

GitHub.com only. No ruleset edits or deletion, legacy branch protection management, repository creation,
visibility, topics, collaborators or secrets. No saved plans, state or
concurrency; no glob exclusions; no rollback.
