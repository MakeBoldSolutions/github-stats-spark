---
id: ps-007
title: Alert history and remediation metrics
status: complete
order: 70
depends_on: [ps-006]
blockers: []
delivery: ["branch 009-work-ps-007-alert-history", "commit eeaee97 (fast-forwarded onto main)"]
---

# ps-007: Alert history and remediation metrics

## Outcome

The platform shows new, resolved, recurring, and aging alerts, historical security debt, and remediation
turnaround at portfolio, client, and repository level.

## Current Reality (before delivery)

ps-006 stores alert records and per-collection observations; nothing interprets them over time yet.

## Scope and Independence

In scope: lifecycle derivation (opened, fixed, dismissed, reopened/recurring) from stored observations;
security-debt and median/percentile time-to-remediate calculations; trend chart and new/resolved badges
using existing Chart.js components; configurable retention with compaction; source-removed alerts shown
as such, not "resolved"; freshness indicators.

Out of scope: notifications, reports, new scoring models.
Standalone: adds analysis to a working security view.

## Future Health

Deterministic calculations, reusable by reports (ps-018). Retention policy shared with other collectors.

## Dependencies and Decisions

Developer decision, 2026-12-05: retention deferred. All stored history is kept and nothing is pruned or
compacted; the server held ~920 counts observations after two weeks (~25k rows a year) and 989 alert rows,
so pruning solved no current problem. Revisit when volume warrants it.

History is derived from GitHub's own `created_at`, `fixed_at` and `dismissed_at` on each stored alert, so
trends reach back before the stack existed (2023-01 on the server) without snapshots. An alert row keeps
only its current state, so registry migration 7 logs each state change seen by a successful read, from
deployment on; recurrence also counts a later alert for the same advisory, package and manifest after an
earlier one closed. The calculation runs in the dashboard over the scoped alert file, as of the file's
generation time. Server-only: nothing reaches the public export.

## Completion Expectations

A test alert shows new, then resolved with a turnaround time; failed collections do not close alerts;
retention prunes without losing lifecycle facts; pytest covers derivation and edge cases (reopen, source
removed, gaps in collection).

Met in code and tests (merged 2026-12-05): pytest covers state-change logging (first sighting is not a
change), a failed read or an alert missing from a later read closing nothing, reopen times in the export,
alerts of a removed source counted apart without names, and a deterministic export; vitest covers new and
resolved, time to fix (median, 90th percentile, fixed only), recurrence, aging, the monthly trend, the
History panel, badges and scoping. The calculation run on the server's alert file (989 alerts) gave an
open total of 305 matching the live count, a median time to fix of ~20 days (p90 ~132) over 607 fixed
alerts, and 15 recurring.

Deployed 2026-12-06 at eeaee97 after a verified registry backup (`registry-20261206T052738Z.db`);
migration 7 applied; the public site still serves no alert data. Still to confirm on the server: the
History panel in the browser, and the export's reopen times and uncollected-alert count after the next
security refresh. Retention and compaction are not built (see Decisions).
