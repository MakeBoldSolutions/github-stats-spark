---
id: ps-010
title: Pull request and CI evidence
status: complete
order: 210
depends_on: [ps-003, ps-005]
blockers: []
delivery: ["branch 011-work-ps-010-pull-request", "commit e822c9c", "merge 869cb63"]
---

# ps-010: Pull request and CI evidence

## Outcome

For every eligible repository the workbench keeps a complete, current record of each open pull request and
of the default branch's CI results, so the administrator can see every outstanding pull request across the
portfolio in one place, with the facts needed to decide what to do with it.

## Current Reality

`fetcher.fetch_pull_request_summary` keeps counts only (open, draft, review requested, oldest). The Actions
summary counts 20 recent runs; `has_ci_cd` means workflow files exist. The latest release tag and date are
collected (`cache_refresh_metadata.py`). Nothing per pull request or per workflow is stored. On 2026-12-06,
39 pull requests were open across 17 eligible repositories (37 from Dependabot), found only with `gh`.

Refocused 2026-12-06 from "GitHub delivery evidence": deployment records and Dependabot-to-alert matching
dropped; the release timeline stays deferred (ps-015).

## Scope and Independence

In scope, for eligible repositories (ps-005): each open pull request with number, full title, author (bot or
person), created, updated and last activity, labels, draft, mergeability and conflicts, the result of each
check and of required checks, and whether it is a dependency update (with Dependabot's package, ecosystem,
from/to versions, update size and group when it provides them); pull requests closed since the last
collection, so outcomes are known; the latest result of each default-branch workflow, with conclusion,
SHA and time; the latest release. Stored as timestamped observations, collected incrementally and kept
independent of the push-based cache. A cross-repository pull request view with filter, sort, group and CSV
export, linking to GitHub.

Out of scope: judging whether tests ran (ps-026), dispositions and recommendations (ps-027), deployment
inference, history beyond what is needed to show changes.
Standalone: replaces manual `gh` searches with an inventory.

## Future Health

Keep SHA, URLs and pull request numbers as stable keys for ps-026 and ps-027. Use conditional requests
where supported. Split `fetcher.py` (over 800 lines, constitution Principle I) or collect in a new module
rather than growing it. "None" (no pull requests, no workflows, no releases) stays distinct from
"unavailable" and "unauthorized".

## Dependencies and Decisions

Delivered prerequisites: ps-003; ps-005 for the eligibility rule. Open: how far back to read closed pull
requests on first collection (recommend 90 days); whether supersession is shown only when Dependabot or
GitHub says so (recommended: yes, never from similar titles).

## Completion Expectations

The inventory's open pull requests match GitHub for every eligible repository and contain none from
private or archived ones; repeated collections create no duplicates; a merged or closed pull request leaves
the open list at the next collection; check results and dependency detail match the pull request page;
tests cover incremental collection, rate limits and the none/unavailable distinction.

## Delivery (2026-12-06)

- `src/spark/maintenance/` collects, per stewarded repository, open pull requests, those closed since the
  last read (90 days on the first), required checks (branch protection or rulesets), the latest release and
  the latest default-branch run of each workflow; Dependabot detail is parsed from Dependabot's own text;
  last human activity ignores bot-only events. Registry migration 9; per-repository read status; runs after
  every successful or partial collection with its own `pull_requests` status entry.
- Maintenance section in the dashboard: filter, sort, group, CSV export, Repositories table; the file is
  under `/data/` (sign-in) and refused by the Pages check.
- Deviation: only the latest default-branch run per workflow is kept, not one row per SHA.
- Verified on the server after deploy (backup `registry-20261206T212808Z.db` first): 38/38 repositories
  read, 25 open pull requests. Against `gh search prs` for both owners (31): the 9 missing are in private,
  archived or fork repositories; 3 extra come from the other two enabled sources. Signed out, the file
  returns 401.
- Open check: a merged pull request leaves the open list after the next collection.
