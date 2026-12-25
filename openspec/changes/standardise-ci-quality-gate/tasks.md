# Tasks

## 1. Specification

- [x] 1.1 Write the proposal, design and `continuous-integration` delta, and verify with `openspec validate standardise-ci-quality-gate --strict`

## 2. Aggregate gate

- [x] 2.1 Replace the count-based `ci-result` step with the named-result check and `permissions: {}`, keeping `needs: [quality, tests, packaging]`; verify with `actionlint`
- [x] 2.2 Run the step script verbatim against fixtures (all success, failure, cancelled, skipped, null, missing, empty, unexpected, extra job, malformed JSON, empty or shortened required list) and confirm only "all success" passes and failures name the job
- [x] 2.3 Evaluate the unchanged concurrency expressions for two commits on one PR, different PRs, forks with the same branch name, two `main` pushes and two manual dispatches; confirm cancellation only for superseded PR runs and no group shared with `audit.yml` or `macos.yml`
- [x] 2.4 Run `git diff --check` and confirm only the workflow and this change's files differ from `main`

## 3. Hosted verification (after a pull request is opened)

- [ ] 3.1 Confirm the PR shows a check named exactly `CI result`, after the quality, both test and packaging jobs, and that it passes
- [ ] 3.2 Push a genuine follow-up commit while CI is running and confirm the earlier run is cancelled and the new commit receives a full run
- [ ] 3.3 Confirm the audit workflow is not cancelled by CI and remains outside `CI result`
