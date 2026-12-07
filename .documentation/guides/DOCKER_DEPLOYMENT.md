# Docker Deployment (self-hosted)

Runs the existing dashboard as a Docker stack: `web` (nginx serving the built React app) and `worker`
(a scheduler that runs the `spark` CLI on an interval). GitHub Pages and the CLI are unchanged.

## Quick start (local)

```bash
cp docker/env.example .env      # set SPARK_USER and a token (see below)
docker compose up -d --build    # web + scheduled worker (collects on start)
sh docker/smoke.sh              # http://127.0.0.1:8086
```

Open <http://127.0.0.1:8086>. The page shows data once the first collection finishes.

## Scheduled collection

| Variable | Default | Meaning |
| --- | --- | --- |
| `SPARK_USER` | required | GitHub user(s), comma separated. **Seeds the source registry on first start only**; after that the registry is authoritative. |
| `SPARK_REFRESH_INTERVAL` | `6h` | time between runs (minimum `60s`) |
| `SPARK_RUN_ON_START` | `true` | collect immediately when the worker starts |
| `SPARK_RUN_TIMEOUT` | `2h` | a run longer than this is stopped and reported failed |
| `SPARK_RETRY_DELAY` | `30m` | wait before retrying after a failed run |
| `SPARK_MIN_RATE_REMAINING` | `300` | skip a run while GitHub quota is below this; resumes after reset |
| `SPARK_EXTRA_ARGS` | empty | extra `spark unified` flags, e.g. `--include-ai-summaries` |

How a run works: the worker runs `spark unified` in a staging directory, checks that repository data was
produced, and only then swaps it into the served volumes with an atomic symlink rename. A failed or
interrupted run publishes nothing, so the dashboard keeps the last good data. Each run updates
`/data/status.json`, which the dashboard header shows as **up to date**, **refreshed with errors**,
**refresh paused** (rate limit), or **last refresh failed**. To force a run now, use **Collect all now**
in Admin (or restart the `worker` container). `docker compose ps` shows the worker as unhealthy if its loop stops.

The first run after upgrading from the one-shot setup moves the existing `users` directory into
`.releases/legacy-*` and replaces it with a link (a brief one-time gap). Only the two newest releases are kept.

## Storage

| Volume | Holds | Notes |
| --- | --- | --- |
| `spark-data`, `spark-output` | generated JSON, reports, screenshots | rebuildable; mounted read-only in `web` |
| `spark-cache` | GitHub API cache | rebuildable |
| `spark-config` | `config/spark.yml`, themes | seeded from the image on first creation; edit here to change settings (the seeded copy then wins over later image updates) |

## GitHub token

Grant the least access that works:

- **Collection token** (`GITHUB_TOKEN`, or a saved connection per source): a fine-grained token
  limited to **public repositories** (read-only), plus **Dependabot alerts: read** on the stewarded
  repositories if you want the Security view, and **Pull requests: read**, **Actions: read** and
  **Administration: read** (required checks from branch protection) for the Maintenance view. No private repository access: the workbench stewards
  public repositories only, and discovery never stores a private repository even when the token can
  read it.
- **Pages publish token**: a separate fine-grained token with **Contents: read and write** on the
  Pages repository only (see `github-pages-publishing.md`). Never reuse it for collection.
- Set an expiry on both; the Tokens tab warns 14 days ahead.
 Prefer a secret file over `GITHUB_TOKEN`, which is visible via
`docker inspect`: put the token in `./secrets/github_token`, add a bind mount of it to the worker
(for example `./secrets/github_token:/run/secrets/github_token:ro`) and set
`GITHUB_TOKEN_FILE=/run/secrets/github_token`. `secrets/` is excluded from images.

## Home server (Ubuntu, Portainer)

1. In Portainer: Stacks → Add stack → Repository (this repo, branch with these files) or paste
   `docker-compose.yml`.
2. Stack variables: `SPARK_USER`, `GITHUB_TOKEN` (or the secret-file approach), `BIND_ADDRESS=192.168.1.197`,
   `WEB_PORT=8086`.
3. Deploy. Both containers become healthy; the worker collects on start and then every interval.
4. To collect immediately, use **Collect all now** in Admin (or **Collect now** on one source), or restart
   the `worker` container in Portainer.
5. Browse to `http://192.168.1.197:8086` from the LAN.

The default bind is `127.0.0.1`; the app has no authentication yet, so keep it on the trusted LAN and do
not forward the port. Do not enable private repositories until the private-data boundary item ships.

## Troubleshooting

- Dashboard says data failed to load: check `docker compose logs worker` and the status line in the header.
- `no GitHub token` error: set `GITHUB_TOKEN` or `GITHUB_TOKEN_FILE`.
- Reset collected data only: `docker compose down` then `docker volume rm github-stats-spark_spark-data
  github-stats-spark_spark-output github-stats-spark_spark-cache`. Keep `spark-config`.


## Managing sources (organizations, repositories, users)

Sources live in a SQLite registry (`/app/config/registry.db`, in the `spark-config` volume, so it
survives container recreation). Manage them from the worker container (uses its `GITHUB_TOKEN`):

```sh
docker compose exec worker python -m spark.registry add org MyOrg --client "Acme" --create
docker compose exec worker python -m spark.registry add repo owner/name
docker compose exec worker python -m spark.registry list
docker compose exec worker python -m spark.registry exclude owner/name
docker compose exec worker python -m spark.registry disable 3
```

- Each cycle the worker re-discovers every enabled source (all pages), de-duplicates repositories by
  case-insensitive full name, and publishes `data/portfolio.json` with per-source status. A source
  that fails (`not_found`, `no_access`, `sso_required`, `rate_limited`) is reported there and makes the
  run `partial`; other sources are unaffected.
- Removing a source never deletes repositories (or collected data). Delete orphans explicitly with
  `python -m spark.registry prune`.
- Full per-repository analytics (`data/users/<name>/...`, the dashboard) still run for `user` sources.
  Organization and explicit-repository sources currently appear in `portfolio.json` only.
- Client, project and application names must already exist (create them on the admin **Lists**
  tab); an unknown name is rejected so a typo never creates a second client. Pass `--create` to
  `add` or `assign` to create a missing name on purpose.
- Back up `registry.db` (stop the worker, or use `sqlite3 registry.db ".backup out.db"`).

## Admin UI (sign-in, sources, tokens)

A third service, `api`, serves the admin API. It has no host port; the web container proxies `/api`
to it, so it is exactly as reachable as the dashboard (keep `BIND_ADDRESS` on the LAN). The
dashboard shows a **Sources** page only when the API answers; on GitHub Pages it never appears.

**First start**
1. Generate an encryption key once and keep it outside the database:
   `docker compose run --rm api python -m spark.api generate-key` -> set it as `SPARK_SECRET_KEY`
   (or point `SPARK_SECRET_KEY_FILE` at a secret file). Set it on the stack so both `api` and
   `worker` see it. Losing or changing it makes saved tokens unreadable (re-enter them).
2. Set `SPARK_ADMIN_USER` and `SPARK_ADMIN_PASSWORD` (12+ characters). The administrator is created
   on first start and the variables are ignored afterwards; **remove the password from the stack
   once you can sign in**. Alternatively run `docker compose exec api python -m spark.api create-admin`.
3. Open the dashboard, choose **Sources**, and sign in.

**What it does**
- **Sources:** add an organization, user or repository. Access is validated against GitHub first;
  a source that cannot be read is not saved and the error says what to fix. Disable, re-enable or
  remove sources; removing never deletes collected repositories.
- **Repositories:** include/exclude, assign to a client, project and application from dropdowns, and
  classify by domain (one repository at a time, or select several and classify them in bulk). The
  **Show** filter lists repositories with no client or no value in a domain, and **Not stewarded,
  with reason** lists every repository left out of the portfolio and why.
- **Stewardship rule:** one rule decides what is collected, measured and exported: public,
  non-archived repositories reached by an enabled source, not excluded, and not a fork unless you tick
  **Include this fork**. Archived repositories get no collection, alerts or measures. Private
  repositories are never stored (an upgrade to schema 8 removes any stored before, after saving
  `registry.db.pre-v7.bak`; a repository that turns private is removed at the next discovery).
- **Lists:** create, rename, retire, restore and merge clients, projects and applications. A project
  with no client is internal. Retiring hides an entry from the dropdowns but keeps it on whatever
  already uses it; merging moves every repository and source onto the entry that stays. Likely
  duplicates (for example "Acme" and "Acme, Inc.") are suggested, never merged on their own.
- **Domains:** named lists of allowed values. Tier, Type, Lifecycle (one value each) and Stack
  (several values) are provided and editable; add your own. A value's key never changes, its label
  can. A value or domain in use can only be retired, not deleted. Classifications are written to
  `data/portfolio.json` (every active domain is listed per repository, empty when unassigned) on
  the worker's next cycle.
- **Tokens:** save fine-grained personal access tokens (read-only; one per user or organization),
  encrypted at rest. A token's expiry is tracked: the page warns when one is within 14 days, and a
  source whose token has expired reports `connection_unusable` instead of silently using another.
  Sources without a token use the stack's `GITHUB_TOKEN`.
- **Collect all now:** asks the worker to collect every source; it starts within seconds.
- **Collect now** (on a source in the Sources table, or above a dashboard scoped to one source):
  collects only that source, refreshes the Dependabot alerts of its repositories, and publishes Pages.
  Other sources' data and the regular schedule are unchanged. Repository data is still fetched only
  for repositories pushed since they were last collected. Each source shows its latest collection
  (time, outcome, reason) in the Sources table.
- **One collection at a time:** while a collection runs, or a request is already waiting, a new
  request is refused with "a collection is running" (or "already waiting") rather than queued. Try
  again when it ends. A lock left by a worker that stopped mid-run is released when the worker
  starts, and ignored after 10 minutes without a heartbeat.

**Scope and sections**
- **Scope:** the bar under the header chooses what every section shows: the whole portfolio, a
  client (repositories with no client are **Internal**), a source, or one repository, filtered by
  any domain value. Each list offers only choices within the levels above it. The scope is part of
  the URL (`?client=Acme&source=acme&repo=Acme/web&d.tier=core`), so a link or reload restores it;
  older `?user=<source>` links still work. Overview, Insights, Health and Security all follow it.
- **Sections:** Overview, Insights, Health, Security and Admin. Sites, Delivery and Presence appear
  only once those capabilities collect data. Old `#sources` links open Admin. On a phone, sections
  that do not fit in the bottom bar are under **More**.
- **One number per fact:** wherever an open Dependabot alert count appears (Health, the repository
  drawer, the fix-score prompt, exports), it comes from the stored alerts behind Security, not the
  first-page summary taken during collection. The attention score itself is still computed at
  collection time. A repository whose alerts could not be read shows why, never zero.
- **Links:** a repository name in Security opens that repository's details; the details drawer has a
  Security panel listing its open alerts.
- **Reload data** (footer) re-reads the published files in the browser. **Collect all now** and
  **Collect now** (Admin) ask the worker to collect from GitHub.

**Security notes**
- Passwords are stored as Argon2id hashes; session cookies are `HttpOnly`, `SameSite=Strict`, and only
  a hash of the session token is stored. Writes require a CSRF token and a matching `Origin`.
  Five failed sign-ins lock that username for 15 minutes. Changing the password signs everyone out.
- Generated data needs sign-in: nginx admits `/data/` and `/output/` only after the API confirms the
  session (`GET /api/session/check`, through `auth_request`). Signed out, the dashboard opens the
  sign-in and reloads once you sign in. `/healthz`, `/api/health` and sign-in stay open. The browser
  keeps no offline copy of the data (the service worker does not cache it, and sign-out clears the
  offline store). The public GitHub Pages export is unaffected. After upgrading, sign in again once:
  the session cookie now covers the whole site instead of `/api` only.
- The API is plain HTTP on the LAN. Set `SPARK_COOKIE_SECURE=true` only behind HTTPS.
- Tokens are never returned by the API or written to logs. Back up `registry.db` and the key
  separately: the database alone cannot be used to recover saved tokens.
- `docker/smoke.sh` checks that generated data and the API refuse unauthenticated reads (401); with
  `SPARK_ADMIN_USER` and `SPARK_ADMIN_PASSWORD` set it also signs in and reads the data.

## Operations: backup, restore, upgrade, rollback

### What to protect
| Item | Where | Rebuildable? |
|---|---|---|
| Registry database (sources, portfolio, history, admin, encrypted tokens) | `spark-config` volume, `registry.db` | **No** - back it up |
| Encryption key (`SPARK_SECRET_KEY`) | stack env or secret file | **No** - store it **separately** from backups |
| `config/spark.yml` | `spark-config` volume | Copied alongside each backup |
| Generated JSON, screenshots, API cache | `spark-data`, `spark-output`, `spark-cache` | Yes - the next collection recreates them |

A backup without the key still restores sources and history, but saved tokens become unreadable
(re-enter them). A key without a backup restores nothing.

### Dependabot alerts
After every full collection (scheduled, on start or "Collect all now"), and between collections every
`SPARK_SECURITY_INTERVAL` (default `6h`, minimum `15m`, `off` disables the reads altogether), the worker reads every Dependabot alert (open, dismissed and fixed, all pages) for
each **public** repository an enabled source reaches. Alerts are kept in the database, one observation
of the counts is added per read, and `/data/security/dependabot.json` is rewritten for the **Security**
view, so a fix pushed before a collection shows in the Security view after it. "Collect now" on one source refreshes only that source's
repositories and leaves the schedule and the `security` status entry unchanged. The result appears in `/data/status.json` under `security`.

The token needs read access to Dependabot alerts: for a fine-grained token, the **Dependabot alerts**
repository permission set to read. A repository that cannot be read is listed in the view's Coverage
panel with its reason (alerts disabled, token cannot read them, GitHub unreachable, not checked yet),
so it is never shown as having zero alerts. The refresh stops early, and resumes next time, when the
GitHub rate limit falls below `SPARK_MIN_RATE_REMAINING`.

The view's **History** panel shows, for the scope selected: alerts new and resolved in the last 30
days, time to fix (median and 90th percentile, fixed alerts only), recurring alerts (reopened, or the
same advisory again after an earlier alert closed), open alerts by age, and alerts opened, resolved
and open per month for the last 12 months. It uses GitHub's own opened, fixed and dismissed dates, so
it reaches back before the stack was installed. Reopenings are recorded from the time this version is
deployed. A failed or partial read never closes an alert, and alerts of a repository no source
collects any more are counted apart rather than as resolved. All stored history is kept; nothing is
pruned.

### Pull requests and CI
After every successful or partial collection (and "Collect now" for one source, limited to its
repositories) the worker reads each stewarded repository's open pull requests, those closed since the
last read, its required checks, latest release and the latest default-branch run of each workflow.
`/data/maintenance/pull-requests.json` is rewritten for the **Maintenance** view (signed-in only; never
published to Pages) and the result appears in `/data/status.json` under `pull_requests`. Set
`SPARK_PULL_REQUESTS=false` to turn it off.

The view lists open pull requests (and those closed in the last 90 days) with author, Dependabot
ecosystem, packages and update size, check and required-check state, conflicts, age and days since a
person last acted on it; filter, sort, group and export them. A repository that cannot be read keeps
its last evidence and shows its reason in the Repositories table. Pull requests are kept in the
database indefinitely. The refresh stops early when the GitHub rate limit falls below
`SPARK_MIN_RATE_REMAINING`.

### Functional assurance
The Maintenance view also shows, per repository, whether tests run on pull requests and on the default
branch, how old the default branch's result is (stale after 30 days), whether it builds, and whether
automatic merging is gated on a build and a test among the required checks. Missing or unclassified
evidence is never shown as passed.

Record each repository's baseline in **Admin → Repositories → Baseline**: its kind, core function and
validation approach, or that validation does not apply. When a job's name does not say what it does
(for example `validate` running both build and tests), declare it there, one per line, such as
`validate: build, test`; a workflow can be declared by its name the same way. The assessment is redone
from stored evidence within seconds of saving; the view picks it up on its next refresh.

### Website availability
Register each environment's URL on an application in **Admin → Sites** (production, staging or
development). Every `SPARK_SITES_INTERVAL` (default `5m`, minimum `1m`, `off` disables it) the worker
requests each enabled environment, `SPARK_SITES_CONCURRENCY` at a time (default 4), and records the
status code, response time, redirects, certificate expiry and, when it fails, why: DNS, connection,
TLS, timeout, an error status or too many redirects. A site is **up** when the final response is 2xx
or 3xx within `SPARK_SITES_TIMEOUT` seconds (default 10). Two failed checks in a row open an
incident; the next successful check closes it. Certificates are flagged at 21 days and again at 7.
`/data/sites/sites.json` is rewritten after every round for the **Sites** view; it is never part of
the public Pages export.

The checks run on their own thread, so a long GitHub collection does not delay them. Raw results are
kept 30 days; a daily summary per environment and every incident are kept after that. An environment
is paused or retired, never deleted, so its history stays.

Only public internet addresses are checked. A URL that names this server, the home network, a
link-local or metadata address, or a name ending in `.local`, `.lan` or similar is refused when it is
registered; every DNS answer and every redirect target is checked again before connecting, and the
connection goes to the address that was checked. No credentials or cookies are sent. Uptime is what
this server observed: an outage of the home connection shows as downtime on every site.

### Automatic backups
The worker takes a **verified** backup shortly after start and then every `SPARK_BACKUP_INTERVAL`
(default `24h`), into the `spark-backups` volume (`/app/backups`), keeping the newest
`SPARK_BACKUP_KEEP` (default 14). Backups use SQLite's online backup API, so they are consistent while
the API and worker run. A backup that fails verification is deleted, never kept. The result appears in
`/data/status.json` under `backup` (no paths or secrets); set `SPARK_BACKUP_INTERVAL=off` to disable.

```sh
docker compose exec worker python -m spark.backup create     # take one now
docker compose exec worker python -m spark.backup list
docker compose exec worker python -m spark.backup verify /app/backups/registry-<time>.db
```

**Off-host copy.** The volume is on the same disk as the database, so also copy it elsewhere
(another disk, a NAS share, cloud storage). Example, nightly from cron on the host:

```sh
docker run --rm -v github-stats-spark_spark-backups:/b:ro -v /mnt/nas/spark:/out alpine   sh -c 'cp -a /b/. /out/'
```

### Restore (also onto a clean host)
1. Install the stack on the new host with the **same** `SPARK_SECRET_KEY`; do not start collecting yet.
2. Stop the writers: `docker compose stop api worker`.
3. Restore (the current database, if any, is first saved as `registry.db.before-restore-<time>`):
   ```sh
   docker compose run --rm --no-deps -v spark-backups:/app/backups worker      python -m spark.backup restore /app/backups/registry-<time>.db
   ```
   Restore refuses a corrupt backup, a backup from a newer release, or a database still in use.
4. `docker compose up -d`. Sign in and confirm your sources, repositories and tokens are present.

Rehearse this once on a scratch path (`--db /tmp/drill.db`) so the first real restore is not also the first try.

### Upgrade and rollback
- **Upgrade:** take a backup (`python -m spark.backup create`), then redeploy the new ref. If the new
  release changes the database schema, the first start **automatically keeps the old database** as
  `registry.db.pre-v<N>.bak` before migrating. Then run `docker/smoke.sh`.
- **Rollback:** an older release refuses to open a newer schema, so roll back in two steps:
  redeploy the previous ref, then restore the pre-upgrade backup (or `registry.db.pre-v<N>.bak`)
  with the restore steps above. If the schema did not change, redeploying the previous ref is enough.
- **Pin releases:** set `SPARK_IMAGE_TAG` (for example `1.4.0`) and `SPARK_REVISION` (the commit) so images
  are named and traceable (`docker inspect` shows the revision label); build on the server from git,
  as Portainer already does - no registry is needed for a single host.

### Health
`docker ps` health turns **unhealthy** when: the web or API stops answering; the worker loop stalls
(no heartbeat for 2 minutes); collection has not succeeded for two refresh intervals (or has failed three
times with no success); or backups have been failing for two backup intervals. The reason is in
`docker inspect --format '{{json .State.Health}}'`. Containers restart on crash (`unless-stopped`);
unhealthy ones are reported, not restarted, so a persistent fault stays visible.

### Limits and logs
Each service has a memory/CPU/process cap (web 128 MB/0.5, api 256 MB/0.5, worker 1 GB/1.0) so the stack
coexists with other home-server workloads, and logs rotate at 10 MB x 3 files per container.
Raise the worker's `mem_limit` in `docker-compose.yml` if a very large portfolio runs out of memory.

### Secrets from files
To keep credentials out of `docker inspect` and the Portainer stack, use the override
`docker-compose.secrets.yml` (see the comments at its top): the GitHub token, encryption key and admin
password are read from `./secrets/*` files mounted at `/run/secrets`.
