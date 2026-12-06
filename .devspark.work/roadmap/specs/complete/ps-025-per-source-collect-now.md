---
id: ps-025
title: Per-source collect now
status: complete
order: 65
depends_on: [ps-004, ps-021]
blockers: []
delivery: ["branch 008-work-ps-025-per-source", "commit 93dc51c (fast-forwarded onto main)"]
---

# ps-025: Per-source collect now

## Outcome

The administrator can collect one source (user, organization, or repository) on demand and see that
source's dashboard, attention scores, and Dependabot alerts updated within minutes, without waiting for
the 6-hour schedule or collecting every other source.

## Current Reality (before delivery)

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
per-source last-collected time and outcome shown in status; a second request while one is waiting or
running is refused (see Decisions); a scoped run does not move the full collection's schedule; rate-limit skips are reported as
they are today.

Out of scope: per-repository collection inside a user or organization source, webhooks or push-triggered
collection, changing the schedule interval.
Standalone: the existing full Refresh now keeps working unchanged.

## Future Health

One request model for full and scoped runs rather than a second path. Keeps webhook-triggered collection
(a later option) a matter of inserting the same scoped request.

## Dependencies and Decisions

Relies on ps-004 (admin API, refresh requests) and ps-021 (per-source jobs and slugs).

Developer decision, 2026-12-05: no concurrent or queued runs. While a collection is running or a request
is waiting, a new request (full or scoped) is refused with a "try again when it ends" message; nothing is
queued. If a scheduled run and a scoped request coincide, the full run wins and consumes the request. Run
state lives in the registry (a collection lock with a heartbeat, treated as stale after 10 minutes)
because the admin API container cannot read the worker's status file.

## Completion Expectations

Collecting one source updates only that source's files and alerts and leaves the others byte-identical;
the full schedule's next run is unchanged; status shows the source's own last collection; a request for a
disabled or removed source is refused; pytest covers request scoping, de-duplication, and the
partial-publish guarantee.

Met in code and tests (merged 2026-12-05): pytest covers scoped isolation with the other
sources' files byte-identical and the schedule unchanged, refusal while waiting or running, a stale lock,
disabled and missing sources, the rate-limit skip, and a Dependabot refresh limited to the source's
repositories; vitest covers Collect all now, per-source Collect now and the busy message. Registry
migration 6 was applied to a populated v5 database built from the migrations (the developer accepted this
in place of a real-backup run).

Deployed 2026-12-05 at e9833bf after a verified registry backup; migration 6 applied on the server, and
the startup and next scheduled collections succeeded. Still to confirm on the server: collect one source
and confirm only its files and its Pages entry change; a second click while it runs is refused.
