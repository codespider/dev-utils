# Roadmap for `repo settings`

Backlog for the next iteration. Not user documentation; see [repo-settings.md](../repo-settings.md) for current behaviour.

**Next change** — Propose `add-visibility-based-repository-settings` in OpenSpec. Keep it independent of the archived, unimplemented `add-github-branch-protection` proposal (see section 2).

The goal is to apply one policy across an owner’s repositories, including new ones, without maintaining a list of public repos. Keep the CLI stateless. GitHub supplies the current values, TOML supplies the desired values, and only `apply` writes changes.

## Current behaviour

The installed default.toml manages settings, protection and security. Use `--baseline-only` for merged branch cleanup alone. With a file, the baseline is off unless `baseline = true`. Omitted settings stay untouched unless inherited. Audit and plan are read-only. Enforcement happens when someone runs apply.

The table lists all nine supported booleans. These are suggested consumer preferences for a solo maintainer using squash merges. See the packaged policy for current values.

| Setting | Public | Private on GitHub Free | Reason |
| --- | --- | --- | --- |
| `delete_branch_on_merge` | true | true | Clean up merged head branches |
| `allow_squash_merge` | true | true | Keep one commit per merged PR |
| `allow_merge_commit` | false | false | Keep squash as the only merge method |
| `allow_rebase_merge` | false | false | Keep squash as the only merge method |
| `allow_auto_merge` | true | Omit | Let maintainers opt eligible PRs into auto-merge |
| `allow_update_branch` | true | true | Suggest updating a PR branch when it falls behind |
| `has_issues` | true | true | Keep issue tracking available |
| `has_wiki` | false | Omit | Keep documentation in Git |
| `has_projects` | false | false | Enable only where a project board is used |

GitHub Free limits [auto-merge](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/automatically-merging-a-pull-request) and [wikis](https://docs.github.com/en/communities/documenting-your-project-with-wikis) to public repositories. For eligible private repos, consider the same preferences as public repos. Visibility alone cannot establish plan eligibility. Keep at least one merge method enabled.

### Working configuration today

Keep the actual inventory in `personal-infra/github/settings.toml`. The names below are placeholders. Repeat the first override for each eligible public repo until visibility defaults ship.

```toml
version = 1
baseline = true

[repository]
allow_squash_merge = true
allow_merge_commit = false
allow_rebase_merge = false
allow_update_branch = true
has_issues = true
has_projects = false

[overrides."owner/public-app".repository]
allow_auto_merge = true
has_wiki = false

[overrides."owner/project-board".repository]
has_projects = true
```

From the dev-utils checkout, review the plan before confirming a batch. Replace OWNER with the account login.

```sh
config="$HOME/code/personal-infra/github/settings.toml"
uv run repo settings audit --owner OWNER --all --config "$config"
uv run repo settings plan --owner OWNER --all --config "$config"
uv run repo settings apply --owner OWNER --all --config "$config"
uv run repo settings audit --owner OWNER --all --config "$config"
```

Audit exits 3 for drift or incomplete inspection. A second apply after convergence should send no writes and ask for no confirmation.

## 1. Visibility-based settings

**Proposed syntax only.** The current parser rejects the public and private tables. This example shows an optional policy that disables Issues for most private repos and restores them for one.

```toml
version = 1
baseline = true

[repository]
allow_squash_merge = true
allow_merge_commit = false
allow_rebase_merge = false
allow_update_branch = true
has_issues = true
has_projects = false

[public.repository]
allow_auto_merge = true
has_wiki = false

[private.repository]
has_issues = false

[overrides."owner/infra".repository]
has_issues = true
```

Merge individual keys in increasing precedence. **Enabled baseline → common settings → visibility settings → exact OWNER/REPO override.** Explicit false wins over inherited true.

- [ ] Extend `src/repo_organizer/settings/config.py` using `tomllib`. Reject unknown keys and invalid types before discovery. Preserve existing v1 configurations.
- [ ] Read visibility from the existing repository response in `service.py`. When visibility matters, block an unknown, missing or internal value with a reason. Never guess public or private.
- [ ] Use the same effective settings for audit, plan and apply. Recheck visibility before writing. If it changed, skip that repository and request a fresh plan.
- [ ] Test mixed batches, newly discovered repos, case-insensitive overrides, merge-method validation, partial PATCH payloads, unchanged repos and JSON summaries.
- [ ] Update `docs/repo-settings.md` with precedence and examples. Verify a second apply sends zero PATCH requests.

## 2. Default branch protection

The create-only implementation resumes the [archived proposal](../../openspec/changes/archive/2026-12-25-add-github-branch-protection/proposal.md) in `resume-github-branch-protection`. Its spec is in `openspec/specs/github-default-branch-protection/`. Keep protection opt-in. A settings-only run should never call ruleset endpoints.

- [ ] Run the proposed compatibility check on disposable repositories before implementing updates. Verify writable fields, bypass actors, protected settings and plan-limit responses. Fall back to create-only if safe updates cannot be demonstrated.
- [ ] Target `~DEFAULT_BRANCH`. Prevent deletion and force pushes. Require PRs, conversation resolution and, where compatible, linear history. Use zero required approvals for solo maintainers. Preserve stronger existing requirements.
- [ ] For repositories using the shared CI workflow, require only the aggregate `CI result` check. Verify it has run before requiring it. Decide per repo whether branches must be up to date. Avoid blocking the first workflow PR.
- [ ] Keep auto, required and unmanaged modes distinct. Report unavailable protection on private Free repos. Block required protection when it cannot be established. Distinguish permission failures from plan restrictions.
- [ ] Require explicit adoption of existing rulesets. Preserve unrelated rules, check identities, bypass actors and `require_extra_approval_for_unattributed_changes`. Leave inherited rulesets and legacy protections untouched. Refuse unattended weakening.

See [GitHub ruleset availability](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets).

## 3. Operational follow-ups

- [ ] On the next intentional settings change, verify read-back against GitHub. Confirm one PATCH, immediate GET, then optional GET retries after 0.5, 1 and 2 seconds. The retry path has mock coverage. The original stale or missing value was never conclusively diagnosed.
- [ ] Verify minimum supported gh version and fine-grained token permissions for read and write operations. Document the tested combinations.
- [ ] Revisit bounded concurrency only if larger inventories make sequential reads slow. Preserve deterministic output and stop on authentication or rate-limit failures.
