# Design: GitHub repository settings in `repo`

Requirements and scenarios are in the specs; this file records decisions and evidence. Facts were checked on 2026-12-25 against GitHub's REST OpenAPI description, the docs, `gh` 2.108.0 and read-only calls. Ruleset research moved to `add-github-branch-protection`.

## Verified facts

- `PATCH /repos/{owner}/{repo}` accepts `delete_branch_on_merge`, `allow_{squash,merge,rebase}_*`, `allow_auto_merge`, `allow_update_branch`, `has_issues`, `has_wiki`, `has_projects`. **`has_discussions` is not in the PATCH schema**, so it is rejected. `has_projects = true` can 422 where an organisation disabled projects.
- Repository list endpoints return `archived`, `fork`, `default_branch`, `permissions`, `full_name`, `private` but **not** merge settings, so each target needs one `GET /repos/{o}/{r}`. That response carries `permissions` for the authenticated user.
- `gh api`: on HTTP error it exits 1, prints the JSON body on stdout and `gh: <message> (HTTP <code>)` on stderr. `-i` adds status and headers (rate-limit headers) even on errors. `--paginate --slurp` returns one JSON array of pages but cannot be combined with `--jq`, and with `-i` mixes headers into stdout, so paginated calls take the status from stderr. No login prints "gh auth login" guidance; a bad token gives HTTP 401.
- Python 3.14 is required by the project, so `tomllib` is available. It rejects duplicate keys and returns real booleans, so the YAML pitfalls (silent duplicates, `no` as boolean) do not arise.

## D1. Extend `repo`; five small modules

`src/repo_organizer/settings/`:

| Module | Responsibility |
|---|---|
| `__init__.py` | package marker |
| `cli.py` | Click group, options, rendering (text and JSON), exit mapping |
| `github.py` | the single `gh api` runner, response parsing, error classification, redaction |
| `config.py` | TOML load, strict validation, baseline, per-repository merge |
| `service.py` | target resolution and discovery, the pure comparison function, apply/verify loop |

Plain dataclasses and functions; no planner/apply split mirroring IaC tools, no interfaces or registries. `service.py` may be split (for example a `select.py`) only if it outgrows readability during implementation.

`repo_organizer/cli.py` gains one `main.add_command(...)` line. The group callback only stores `--root/--layout`, so settings commands never hit root errors. A new top-level package was rejected: it adds nothing, and either way `pyproject.toml`'s explicit `packages` list must grow, because `repo_organizer.settings` is not picked up by the existing `repo_organizer` entry.

Reused: Click conventions, `UsageProblem`/`OperationFailed`, `git_common.git.redact` (URL userinfo, wrapped with token patterns), the `run_repo` test helpers. `guarded` is not reused: it lives in `repo_organizer/cli.py` (importing it would be circular) and does not know exit 3, so `settings` has its own short mapping.

## D2. `gh api`, not direct HTTP

`subprocess.run(["gh","api","--hostname","github.com","-H","X-GitHub-Api-Version: 2022-11-28", ...])` with the JSON body on stdin (`--input -`), `GH_PROMPT_DISABLED=1` and a timeout. The tool never reads a token. One function, `request(method, path, body=None, paginate=False)`, returns status, headers and parsed JSON; it is the only test seam and where bounded concurrency could attach later. Rejected: a Python HTTP client with `gh auth token` (token passes through our process, extra dependency) and GitHub SDKs (heavy). GitHub.com only; Enterprise Server is not claimed.

Error classification: `gh` missing; 401 or "gh auth login" text -> not authenticated (stop all); 403/429 with `x-ratelimit-remaining: 0`, `retry-after` or "rate limit" -> rate limited (stop writes, show reset); 403 with `x-github-sso` -> permission with an SSO hint; other 403 -> permission (cause uncertain); 404 -> not found or inaccessible (GitHub also hides private repositories this way); 422 -> validation (GitHub's message); 5xx, timeout, network -> transient (no retry); non-JSON or wrong shape -> malformed response.

## D3. Stateless operation and change detection

GitHub is the only source of truth; no state or plan file. `apply` records, per repository, GitHub's immutable repository `id`, the owner, `permissions.admin` and the current values of the settings the plan touches. Just before writing, it re-reads and compares all of them; any difference (identity, ownership, permission or settings) skips that repository with the reason. A renamed or transferred repository keeps its ID but changes `full_name`, which is reported as an ownership change. No transactional claim: repositories are independent and a failure leaves earlier ones applied.

## D4. Selective ownership and the baseline

Desired values are a dict containing only configured keys; presence is `in`, never truthiness, so `false` is a value. Baseline = `{"delete_branch_on_merge": True}`, merged under the config only when no file is given or `baseline = true`.

Why only that setting: it is cheap, reversible and does not touch direct pushes. Merge methods, Wiki, Projects, Issues, auto-merge and update-branch are preferences, so they are opt-in. Zero-config `apply` per repository: if `delete_branch_on_merge` is false, send `PATCH {"delete_branch_on_merge": true}`; otherwise nothing.

## D5. TOML configuration

```toml
version = 1
baseline = false          # true = also manage the built-in baseline

[repository]              # all optional; omitted = untouched
delete_branch_on_merge = true
allow_squash_merge = true
allow_merge_commit = false
allow_rebase_merge = false
allow_auto_merge = false
allow_update_branch = true
has_issues = true
has_wiki = false
has_projects = false

[overrides."owner/awesome-python-talks".repository]
allow_merge_commit = true

[overrides."owner/inference-lab".repository]
has_projects = true
```

Validation is one table of allowed keys and types (about 60 lines) producing key-path errors; no schema framework, no migrations (`version` must equal 1; anything else is an error naming the supported version). Unknown tables such as `[protection]` fail with a message that the key is not supported by this version, which keeps the `add-github-branch-protection` extension unambiguous. Override keys must be `OWNER/REPO`, are matched case-insensitively, and are merged key by key over the top level. Overrides naming repositories that are not selected are mentioned on stderr (not an error, since one file may serve several selections). The merge-method invariant (at least one of squash, merge, rebase enabled) is checked per repository on the effective result (current state with the patch applied).

## D6. Repository selection

All argument and configuration validation happens first, with no GitHub request. Only then are `GET /user` and discovery issued.

Syntax and rules are in the spec. Mechanics: `GET /user` only when needed (`--all` without `--owner`, or to recognise the user's own account). Discovery uses `--paginate --slurp`: own account `GET /user/repos?affiliation=owner&per_page=100`; another user `GET /users/{o}/repos` (public only, noted); organisation `GET /orgs/{o}/repos?type=all&per_page=100` (kind from `GET /users/{o}`). Archived are dropped, forks dropped unless `--include-forks`, and every dropped or excluded name is reported with its reason. Names are de-duplicated before and after fetching (GitHub's canonical `full_name` wins). Exclusions are exact names only; globs can wait for a concrete need.

## D7. Permissions

Reading is allowed for anyone who can read the repository. Appliability comes from `permissions.admin` in the `GET repo` response: `true` -> yes, `false` -> no, absent -> unknown. Only `yes` is writable; `apply` blocks the others before any write and says so. This avoids treating missing data as write access. The documentation will state that repository admin is required, and will list exact token permissions only after confirming them against real calls (task 3.3).

## D8. Batch processing and cost

Sequential. Flow: resolve targets and configuration -> `GET` every repository -> compare -> print the batch plan -> one confirmation -> per repository: re-read (change detection), PATCH, re-read (verify; absent or stale values re-read at 0.5, 1 and 2 s, never re-PATCH) -> summary. Requests normally: a compliant repository costs 1; a changed repository costs 4 (inspect, pre-write re-read, PATCH, verify). These are performance guidance, not a contract; a future version may batch or skip reads. Discovery adds one request per 100 repositories plus at most two small lookups. Authentication failure or rate limit stops everything, in inspection or in writing: no prompt, no write, pending repositories are `not-attempted`; there are no retries, sleeps or rollback. Each repository is accepted only if GitHub's `full_name` equals the selected name (case aside) and, for discovered repositories, the ID equals the discovery ID; after writing, ID and name are checked again. A managed setting GitHub does not report is `unreadable`: never written, `apply` exits 1 for it (readable changes still applied), and a repository with nothing readable-and-different is `incomplete`, not compliant.

## D9. Exit codes

0 success (including compliant, `plan` with changes, explicitly named archived repositories skipped); 1 any failed, blocked, unverified or `changed since plan` repository, declined apply, or `gh`/GitHub failure; 2 bad arguments or configuration, or `apply` needing a prompt with no terminal and no `--yes`; 3 only `audit`, drift or unverifiable compliance with no failures; 130 interrupt. `plan` has no drift flag: `audit` is the CI check, which avoids two spellings of one behaviour. Exit 3 extends the existing contract and is never returned by other subcommands.

## D10. Testing

Mandatory tests are offline. The seam is `github.request`: tests replace it with a small scripted function (a list of expected `(method, path)` -> response, recording calls and failing on unexpected ones), which is enough for sequences like inspect, re-read, PATCH, verify. There is no GitHub simulator. A fake `gh` executable on `PATH` covers only the subprocess layer (argument list, stdin body, error parsing, missing `gh`, redaction). CLI tests use the existing `CliRunner` helpers; one test runs outside a Git repository with a bad `REPO_HOME`. Packaging tests assert `repo_organizer/settings/` in the wheel and run `repo settings --help` from the installed wheel. No new CI job or required check.

## Risks and trade-offs

- `permissions` in the repository response reflects the token's view; if absent we conservatively refuse to write (documented).
- The extra pre-write read adds one request per changed repository, accepted for safe change detection.
- `gh` flag behaviour (`--slurp`) depends on its version; the minimum supported version is determined and documented in task 1.2.
- TOML has no `null`, so "unset" cannot be expressed; omission is the only way to leave a setting alone.
