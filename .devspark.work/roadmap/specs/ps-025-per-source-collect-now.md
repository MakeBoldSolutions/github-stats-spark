---
id: ps-025
title: Per-source collect now
status: proposed
order: 65
depends_on: [ps-004, ps-021]
blockers: []
delivery: []
---

# ps-025: Per-source collect now

## Outcome

The administrator can collect one source (user, organization, or repository) on demand and see that
source's dashboard, attention scores, and Dependabot alerts updated within minutes, without waiting for
the 6-hour schedule or collecting every other source.

## Current Reality

Admin → Refresh now (`POST /api/refresh`) inserts an unscoped row in `refresh_request`; the worker
consumes every pending request at once (`consume_refresh_requests`) and runs a full `run_once`: every
enabled source, then a forced Dependabot refresh of all repositories, then a Pages publish. A run
already collects each source as a separate `spark unified --slug` job into a seeded stage, so the other
sources' published files survive a partial run. Status records one last-run time for the whole
collection, not per source. A manual refresh also resets the next scheduled run.

## Scope and Independence

In scope: a source-scoped refresh request (API and a "Collect now" action on the source in Admin and on
its dashboard); the worker runs only that source's job, refreshes Dependabot alerts only for that
source's repositories, keeps every other source's data unchanged, and publishes Pages once afterwards;
per-source last-collected time and outcome shown in status; duplicate requests for the same source
collapse; a scoped run does not move the full collection's schedule; rate-limit skips are reported as
they are today.

Out of scope: per-repository collection inside a user or organization source, webhooks or push-triggered
collection, changing the schedule interval.
Standalone: the existing full Refresh now keeps working unchanged.

## Future Health

One request model for full and scoped runs rather than a second path. Keeps webhook-triggered collection
(a later option) a matter of inserting the same scoped request.

## Dependencies and Decisions

Relies on ps-004 (admin API, refresh requests) and ps-021 (per-source jobs and slugs). Open: whether a
scoped run while a full run is in progress is queued or dropped (suggest queued).

## Completion Expectations

Collecting one source updates only that source's files and alerts and leaves the others byte-identical;
the full schedule's next run is unchanged; status shows the source's own last collection; a request for a
disabled or removed source is refused; pytest covers request scoping, de-duplication, and the
partial-publish guarantee.
