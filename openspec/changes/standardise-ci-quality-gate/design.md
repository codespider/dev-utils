# Design: Standardise the CI quality gate

This is the reference for the `CI result` contract shared by the owner's repositories. Each repository carries the same job, differing only in its list of required jobs.

## Aggregate job

- Job ID `ci-result`, display name `CI result`, `ubuntu-24.04`, `if: ${{ always() }}`, `timeout-minutes: 5`, `permissions: {}`, one `run` step, no checkout and no actions.
- `needs` lists the required jobs. `REQUIRED_JOBS` repeats them by name. The step reads `toJSON(needs)` from an environment variable, so no expression is interpolated into the shell script.
- The step fails if `REQUIRED_JOBS` is empty, if the job IDs in `needs` differ from `REQUIRED_JOBS`, or if any named job's result is not exactly `success`. `null` or absent results are reported as `missing` and an empty string as `empty`. Every unsuccessful job is reported before the step exits.
- `jq` is preinstalled on the GitHub-hosted Ubuntu image, so nothing is installed.

Why the names are listed twice: `needs.*.result` alone cannot detect a dependency that should exist but does not. The comparison turns a forgotten edit into a visible failure instead of a silently narrower gate.

Why `always()` and not `!cancelled()`: a skipped check satisfies branch protection, so the gate must run and fail whenever its dependencies did not all succeed, including in a cancelled run. A superseded run therefore ends cancelled or failed, never successful. Checks attach to a commit SHA, so the superseded commit's result never affects the newer head commit.

## Concurrency

dev-utils keeps its existing policy:

```yaml
group: ci-${{ github.event_name }}-${{ github.event.pull_request.number || github.run_id }}
cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

The literal `ci-` prefix is this workflow's namespace (`audit-` and `macos-` are used by the other workflows). The standard used in the other repositories adds `${{ github.workflow }}`. Both give identical guarantees, so this file is not changed.

## Verification

- The `run` script is executed verbatim, extracted from the workflow file, against fixture `needs` values: all success, failure, cancelled, skipped, null (abandoned), missing, empty, unexpected, an extra job, malformed JSON, an empty required list and a dropped required job.
- The concurrency expressions are evaluated against representative event fixtures. This is not proof of hosted cancellation, which must be observed on GitHub.
