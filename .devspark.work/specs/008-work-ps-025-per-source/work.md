# Work: ps-025 Per-source collect now

**Status**: Complete

## Intended outcome

A "Collect now" action per enabled source (Admin → Sources and the source's dashboard) collects and
re-scores only that source, refreshes Dependabot alerts only for its repositories, publishes Pages once,
and leaves every other source's files unchanged. Repository data stays change-driven (`pushed_at`,
constitution Principle IV); this is a scoped run, not a force refresh. Status shows each source's own
last collection and outcome. The full schedule's next run does not move.

## Acceptance evidence

- pytest: request scoping to a source; refusal while a collection runs or a request is pending; other
  sources' files byte-identical after a scoped run; schedule unchanged; disabled or removed source refused.
- Migration 6 applied to a populated v5 database (the developer accepted this in place of a real
  registry backup, 2026-12-05).
- Post-deploy (stage: post-deploy, evidence_class: deployed): back up the registry, collect one source,
  confirm only its files and its Pages entry changed and a second click is refused while it runs.

## Exclusions

Per-repository collection inside a user/org source; webhook or push-triggered collection; schedule
interval changes.

## Operating assumptions

Single administrator; self-hosted stack on the home server; one worker process (single-threaded loop).

## Material decisions

- **No concurrent or queued runs** (developer, 2026-12-05): while a collection is running or a refresh
  request is pending, the API refuses a new request (full or scoped) with a clear "collection in
  progress" response; nothing is queued. If a scheduled run and a scoped request coincide, the full run
  wins and the scoped request is consumed by it.

## Current status (2026-12-05)

Implemented and verified locally (uncommitted): pytest 723 passed; vitest 240 passed; black, flake8,
`npm run validate` and `npm run build` clean; mypy shows only the 2 missing-`yaml`-stub errors that
`main` also shows locally. Migration 6 was applied to a populated v5 database built from the
migrations (rows kept, new columns empty, pre-v5 copy saved). The developer accepted that in place of
a real-backup run (2026-12-05).

## Next useful action

`/devspark-create-pr`, then after deployment the post-deploy checks above.
