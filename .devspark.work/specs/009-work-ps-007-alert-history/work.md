# Work: ps-007 Alert history and remediation metrics

**Status**: Complete

## Intended outcome

The Security view shows how Dependabot alerts change over time at portfolio, client and repository
scope: new and resolved alerts per period, open alerts (security debt) over time by severity, aging of
open alerts, recurring alerts, and time to remediate (median and 90th percentile). Server-only: none of
it reaches the public Pages export (constitution Principle VII).

## Acceptance evidence

- pytest: an alert seen open, then fixed, appears as new then resolved with its turnaround; a failed
  or skipped check never closes an alert; a reopened alert is counted as recurring; an alert whose
  repository is no longer reached by an enabled source is shown as "source removed", not resolved;
  gaps in collection do not invent transitions; calculations are deterministic for a fixed clock.
- vitest: trend chart and new/resolved badges follow the scope selector; freshness shown.
- Post-deploy (stage: post-deploy, evidence_class: deployed): the server's existing alerts (back to
  2023) render a trend and turnaround; the public export still contains no alert data.

## Exclusions

Retention and compaction (deferred, see decisions); notifications (ps-008); reports (ps-018); new
scoring models.

## Operating assumptions

Single administrator; self-hosted stack; security refresh every 6 h (`SPARK_SECURITY_INTERVAL`).

## Material decisions

- **Retention deferred** (developer, 2026-12-05): keep all stored history; no pruning or compaction in
  this increment. Basis: the server holds ~920 `dependabot.counts` observations after two weeks
  (~25k rows/year) and 989 alert rows, so pruning solves no current problem. Record retention as a later
  roadmap item when volume warrants it.
- History comes from GitHub's own `created_at`, `fixed_at` and `dismissed_at` on each stored alert
  (back to 2023-01 on the server), so trends need no snapshots. Reopen/recurrence cannot be recovered
  from the current upsert (it overwrites state), so state transitions are logged from now on.

## Current status (2026-12-05)

Implemented and verified locally (uncommitted): pytest 729 passed (`tests`); vitest 251 passed; black,
flake8, `npm run validate` and `npm run build` clean; mypy shows only the 2 missing-`yaml`-stub errors
`main` also shows. Registry migration 7 adds the state-change log. The history calculation run on the
server's current `dependabot.json` (989 alerts, read-only copy) gave a 12-month trend back to 2023-01
data, open total 305 matching the live open count, median time to fix ~20 days (p90 ~132) over 607
fixed alerts, and 15 recurring (repeat advisories). Reopenings are recorded only from deployment on.

## Next useful action

Commit, then `/devspark-create-pr` (or merge as before); after deployment the post-deploy checks above
(back up the registry first: migration 7).
