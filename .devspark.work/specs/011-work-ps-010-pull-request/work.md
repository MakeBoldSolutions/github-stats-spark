# Work: ps-010 Pull request and CI evidence

**Status**: Complete

## Intended outcome

For every stewarded repository (the eligibility rule) the workbench keeps a current record of each open
pull request and of the default branch's latest CI results, plus pull requests closed recently, and shows
them in one cross-repository view so the administrator no longer needs `gh` searches to see what is
outstanding.

## Acceptance evidence

- pytest:
  - per open pull request: number, title, author and whether it is a bot, created, updated and last
    activity, labels, draft, mergeable state and conflicts, each check's result and whether it is
    required;
  - Dependabot updates: package, ecosystem, from and to versions, update size and group, parsed from what
    Dependabot writes;
  - closed or merged since the last run (first run reads 90 days back);
  - superseded only when Dependabot or GitHub says so;
  - latest default-branch run per workflow (conclusion, SHA, time); latest release.
- pytest, collection behaviour: repeated collection creates no duplicates; a closed pull request leaves
  the open list at the next run; private, archived and excluded repositories are never collected; rate
  limit stops early and resumes; "none" stays distinct from "unavailable" and "unauthorized"; a
  repository that cannot be read keeps its last good data and shows its state and reason, and the main
  collection outcome is unaffected (pull request evidence has its own status entry).
- pytest: last human activity ignores bot-only events (Dependabot rebases and pushes) and counts any
  action by a person (review, comment including `@dependabot` commands, pushed commit, label, assignee,
  auto-merge toggled).
- Closed pull requests: the view lists those closed in the last 90 days; the registry keeps every
  closed pull request it has seen.
- vitest: a new top-level **Maintenance** section holds the cross-repository view; it filters, sorts
  and groups (repository, author or bot, ecosystem, age, check state, conflicts), exports CSV and links
  to GitHub; it follows the scope selector.
- Local-only: the evidence file is served under `/data/` (signed in) and never added to the Pages export
  allowlist; a test proves the Pages check rejects it.
- Post-deploy (stage: post-deploy, evidence_class: deployed): registry backup first; the open pull
  requests in the view match `gh search prs --state open` across the stewarded repositories; a merged pull
  request leaves the list after the next collection.

## Exclusions

Whether tests actually ran (ps-026); dispositions, neglect findings and recommendations (ps-027);
deployment inference; release timeline (ps-015); history beyond what shows changes; any write to GitHub.

## Operating assumptions

Single administrator; trusted LAN; self-hosted stack; stewarded repositories from the eligibility rule
(38 at 2026-12-06); collection tokens are read-only.

## Material decisions (developer, 2026-12-06)

- First collection reads closed pull requests back 90 days; later runs read only what changed.
- Superseded only from Dependabot's own note or GitHub's closing reference, never from similar titles.
- Collected with every collection: the scheduled run, Collect all now, and per-source Collect now.
- Last activity must separate a person's activity (review, comment, push, label) from Dependabot's own
  rebases: on 2026-12-06, 22 open pull requests were older than 30 days but only 2 had gone 14 days
  without an update, because Dependabot rebases keep moving `updatedAt`. ps-027's 14-day neglect rule
  needs the human figure. (Basis: `gh search prs --owner markhazleton --owner MakeBoldSolutions --state
  open`, 65 results: 33 stewarded, 29 private, 3 in forks.)
- Clarified 2026-12-06: the view is a new top-level Maintenance section (ps-027's inbox grows there);
  any action by a person counts as human activity, bot-only activity never does; failures are per
  repository with their own status, like Dependabot alerts; closed pull requests shown for 90 days and
  kept in the registry indefinitely.
- Domain invariant: a pull request is identified by repository and number, a default-branch workflow
  result by repository, workflow and SHA; repeated collection never duplicates either.
- Shape (from local evidence): follow the Dependabot pattern: a new collector module (not `fetcher.py`,
  already over 800 lines), registry tables keyed by repository, pull request number and SHA, a worker
  refresh, a `/data/` export, and a dashboard view. One GraphQL query per repository where possible
  (the fetcher already uses GraphQL).

## Delivery (2026-12-06)

- Backend: `src/spark/maintenance/` (`pulls`, `dependency`, `store`, `export`), migration 9
  (`pull_request`, `workflow_result`, `pull_request_coverage`), `src/spark/worker/maintenance.py` run
  from `run_once` after a successful or partial collection (full and per source), `status.json` entry
  `pull_requests`, `SPARK_PULL_REQUESTS` (default on).
- Frontend: top-level Maintenance section (`frontend/src/components/Maintenance/`,
  `utils/pullRequests.js`, `hooks/usePullRequests.js`), following the scope selector.
- Deviation from the domain invariant above: `workflow_result` keeps only the latest default-branch run
  per (repository, workflow), replaced on each successful read, rather than one row per SHA. Repeated
  collection still never duplicates; history of runs is out of scope (exclusions: history).
- Live read against GitHub with a real token: required checks came from rulesets, Texecon #133 was
  superseded by #135, human activity was separated from Dependabot rebases, NuGet bodies parsed.
- Gates: pytest 768 passed (25 new in `tests/unit/test_pull_requests.py`); black, flake8 clean; mypy
  only the existing yaml stub errors; vitest 29 files / 265 tests; frontend lint, format and build pass.
- Knowledge: `.knowledge/architecture/self-hosted-stack.md`; guide:
  `.documentation/guides/DOCKER_DEPLOYMENT.md` (token permissions, Pull requests and CI).
- Post-deploy evidence still to collect: registry backup first, the view matches `gh search prs`, a
  merged pull request leaves the list after the next collection.

## Next useful action

Commit, merge and deploy; then collect the post-deploy evidence.
