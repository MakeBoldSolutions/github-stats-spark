---
title: Self-hosted stack, registry and collection worker
type: architecture
appliesTo:
  - docker-compose.yml
  - src/spark/registry/
  - src/spark/worker/
  - src/spark/api/
---

# Self-hosted stack, registry and collection worker

The self-hosted mode (constitution Principle VII) runs three containers:

- **web** serves the dashboard and the generated files under `/data/` and `/output/`. Those two paths
  need a signed-in session: nginx `auth_request` asks the API (`GET /api/session/check`, 204 or 401).
  The page shell, `/healthz` and `/api/health` stay open; the public Pages export is the only
  unauthenticated copy of the data. The service worker never caches generated data.
- **api** is the administration API (`src/spark/api/`). Every route except `/api/health` and sign-in
  requires a session; state-changing routes also require the session's CSRF token and a matching
  Origin. It mounts only the configuration volume, so it never reads collected data or the worker's
  `status.json`.
- **worker** (`src/spark/worker/`) is a single-threaded loop that collects, backs up, refreshes
  Dependabot alerts and publishes. Website checks run on their own thread.

## Registry

`registry.db` (SQLite, `src/spark/registry/`) is the source of truth for sources, repositories,
classifications, encrypted connections, admin users, alerts and observations. Schema changes are the
ordered `MIGRATIONS` in `src/spark/registry/db.py`; each runs once in its own transaction, and a copy of
the database is saved before migrating. A database newer than the code is refused. Tokens are encrypted
with a key held outside the database (`src/spark/registry/secrets.py`).

## Stewardship rule

`src/spark/registry/eligibility.py` is the one rule for which repositories are stewarded: public, not
archived, reached by an enabled source, not excluded by the administrator, and not a fork unless its
`include_fork` flag is set. Every consumer uses it: `portfolio.json`, the Dependabot collector and its
export, and collection runs (the worker passes each run its stewarded list in
`SPARK_STEWARDED_REPOSITORIES`; a run started without it keeps the collector's own filters). The admin
repository list shows each repository's exclusion reason. Discovery never stores a private repository
and removes one that turned private, with its alert data.

## The API asks, the worker acts

The two processes share only the registry. "Collect all now" and a source's "Collect now" insert a row
in `refresh_request` (a NULL `source_id` means every source). The worker holds the single
`collection_lock` row while it collects and touches its heartbeat every minute; the API treats a lock
older than ten minutes as stale. While a request waits or a collection runs, a new request is refused
(HTTP 409), never queued. A full run consumes any waiting scoped request.

A scoped run collects only that source, refreshes Dependabot alerts only for its repositories, publishes
Pages once and leaves the full schedule unchanged. Each source records its own last collection time,
outcome and reason.

## Publishing collected data

Each collection is built in a stage directory seeded from the current data, then swapped in atomically
(`src/spark/worker/publish.py`), so a failed or partial run never removes another source's files. A
source whose run fails has its folders restored from the published copy before the swap, so its last
good dashboard stays as it was.
Verified registry backups are taken on start and on an interval (`src/spark/backup.py`).
