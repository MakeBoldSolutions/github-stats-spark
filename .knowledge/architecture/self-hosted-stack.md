---
title: Self-hosted stack, registry and collection worker
type: architecture
appliesTo:
  - docker-compose.yml
  - src/spark/registry/
  - src/spark/worker/
  - src/spark/api/
  - src/spark/maintenance/inbox.py
  - src/spark/maintenance/findings.py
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
  Dependabot alerts and pull request evidence, and publishes. Website checks run on their own thread.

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
export, the pull request collector and its export, and collection runs (the worker passes each run its stewarded list in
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

## Pull request and CI evidence

After every successful or partial collection (full or scoped) the worker reads each stewarded
repository with one GraphQL query plus two REST calls (`src/spark/maintenance/pulls.py`): open pull
requests, those closed since the last read (90 days back on the first), the default branch's required
checks (branch protection or rulesets), the latest release and the latest default-branch run of each
workflow. `src/spark/maintenance/dependency.py` reads ecosystem, group, packages and update size from
Dependabot's own branch name, title and body; a pull request is superseded only when Dependabot says
so. Human activity is any action by a person (author, comment, review, event or commit); bot activity
never counts, so Dependabot rebases do not make a pull request look recent.

Pull requests are upserted by (repository, number) in `pull_request` and never deleted. When every
open pull request was read, one stored as open but no longer open is marked closed with
`left_open_at`. A failed read changes no pull request and records its status and reason per
repository in `pull_request_coverage`; it never fails the collection. The refresh writes
`/data/maintenance/pull-requests.json` (signed-in only, never in the Pages export; closed ones shown for
90 days) for the **Maintenance** view, and its outcome to `status.json` under `pull_requests`.
`SPARK_PULL_REQUESTS=false` turns it off.

## Functional assurance

The same read keeps the default branch's head commit and every check reported on it, and whether the
repository allows automatic merging (migration 10). `src/spark/maintenance/assurance.py` turns stored
evidence into conclusions, so a changed baseline or threshold re-assesses without collecting:

- Each check is classified as build, test, smoke, security, deploy or other: kinds the administrator
  declared for that job or workflow (`functional_baseline`, edited in Admin → Repositories through
  `PUT /api/baselines`) win; otherwise conservative rules on the job's own name. A workflow's name counts
  only when declared, and a name that matches nothing is "other", never "test". The basis is kept.
- Per repository: tests on pull requests (the latest recent pull request that ran a test check), tests and
  build on the default branch (head-commit checks, else the latest run of a declared workflow), each as
  passed, failed, missing, unverified, unavailable, unauthorized, unsupported (external commit statuses
  only), stale (older than 30 days) or not applicable (marked in the baseline).
- The auto-merge gate: where automatic merging is allowed or in use, the required checks must include a
  build and a test; otherwise the repository is a gap.

The assessment is written to `/data/maintenance/assurance.json` (signed-in only, never in the Pages
export) after each pull request refresh, and by the worker loop within seconds of a baseline change.

## Maintenance inbox

`src/spark/maintenance/findings.py` derives findings from what the registry already stores, with no
GitHub call: open critical or high Dependabot alerts, a failing default-branch build or test, every open
pull request, test-protection gaps from the assessment, down monitored sites, and a failed Pages
publication (from the worker's status). Each has a stable key (kind, repository, subject, such as
`pull_request:owner/repo#12`) and copyable `gh` commands for each disposition; commands are never run.

`src/spark/maintenance/inbox.py` keeps the `finding` and `finding_disposition` tables (migration 13) in
step. The worker reconciles them about once a minute (`reconcile_inbox` in `loop.py`, which never raises):
a finding no longer seen is resolved, along with its open disposition; one that comes back is reopened
with its history. Only evidence resolves a finding, never a disposition. A new disposition replaces the
open one; a deferral needs a reason and a future review date. Active findings are ordered by level
(security, failing default branch, neglected pull request, test gap, availability, other), Core-tier
repositories first, then oldest first. A pull request with no update or decision for 14 days, or whose
review date has passed, moves to the neglected level; a decision with a review date ahead counts as
attention until then. Deferred findings stay visible and sort last.

The admin API serves `GET /api/inbox` (built from the registry when read, so a decision shows at once)
and `POST /api/dispositions` (session and CSRF; the decider is the signed-in user). The inbox is never
written to `/data/` files or the Pages export.

## Publishing collected data

Each collection is built in a stage directory seeded from the current data, then swapped in atomically
(`src/spark/worker/publish.py`), so a failed or partial run never removes another source's files. A
source whose run fails has its folders restored from the published copy before the swap, so its last
good dashboard stays as it was.
Verified registry backups are taken on start and on an interval (`src/spark/backup.py`).
