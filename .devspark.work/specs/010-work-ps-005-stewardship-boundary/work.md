# Work: ps-005 Stewardship boundary and protected workbench data

**Status**: Complete

## Intended outcome

One eligibility rule decides which repositories the workbench stewards: public, non-archived repositories
of the configured owners; public forks excluded unless the administrator includes one. Every view,
measure and export uses it. The local dashboard and its generated data require sign-in; the public Pages
export is unchanged. A failed or partial collection never replaces the last good public site.

## Acceptance evidence

- pytest: private repositories are not stored by discovery and existing private rows are removed by a
  migration; archived repositories produce no Dependabot collection, alerts in the export, or measures;
  a fork is excluded until included and then collected; the administrator's repository list shows each
  excluded repository with its reason (private never appears at all); one eligibility function is used by
  registry export, collection jobs and the Security collector.
- Unauthenticated requests to `/data/` and `/output/` get 401 through nginx; signed-in requests succeed;
  `/healthz` and `/api/auth` stay reachable; the Pages export and its check are unchanged.
- A collection with a failed source publishes the failed source's previous files unchanged (seeded stage).
- vitest: the dashboard sends the user to sign-in when data returns 401.
- Post-deploy (stage: post-deploy, evidence_class: deployed): registry backup first; the migration removes
  private rows on the server; the inventory count drops from 45 to the eligible set; signed-out browser sees
  sign-in; github-stats.makeboldspark.com unchanged.

## Exclusions

Historical archived list (later, with the public site work); private or client repository support; roles;
internet exposure; LAN TLS.

## Operating assumptions

Single administrator; trusted LAN; self-hosted stack under Portainer; owners `markhazleton` and
`MakeBoldSolutions`.

## Material decisions (developer, 2026-12-06)

- Sign-in required for the whole local dashboard: every `/data/` (and `/output/`) file. The public Pages
  site stays open.
- Discovery stops storing private repositories; a migration removes existing private rows after a backup.
- Archived repositories are excluded and listed with the reason "archived"; no historical list yet.
- Forks: excluded by default, included on demand per repository (roadmap decision 2026-12-06).
- Existing behavior verified in code: each collection stage is seeded from the published tree
  (`worker/loop.py`, `publish.seed_stage`), so a failed source keeps its last good files; a test proves it.

## Delivered (2026-12-06)

- `src/spark/registry/eligibility.py`: the one rule (reasons private, archived, fork, excluded,
  no_enabled_source). Used by `registry/export.py`, `security/export.py`, `worker/security.py` and
  collection runs (worker passes `SPARK_STEWARDED_REPOSITORIES`; `unified_data_generator` keeps only
  those, fetching forks so an included fork is collected).
- Migration 8: `repository.include_fork`; private rows and their alerts/coverage/transitions removed
  (links and classifications cascade). Discovery skips private repositories and forgets one that turned
  private (`store.forget_repository`).
- API: `/api/repositories` returns `stewarded`, `exclusion_reason`, `exclusion_label`, `include_fork`;
  PATCH accepts `include_fork`; `GET /api/session/check` (204/401); session cookie path `/`.
- nginx: `auth_request` on `/data/` and `/output/`; `/healthz`, `/api/health`, sign-in, page shell open.
- Frontend: `services/authGate.js` (401 on data -> sign-in, clears offline store, reloads after sign-in;
  sign-out clears offline store); service worker never caches `/data/` or `/output/`; Admin repository
  list shows reasons, a "Not stewarded" filter and "Include this fork".
- Found and fixed: with one source failing and another succeeding, the failed source's half-written files
  were published. The worker now restores a failed source's folders from the published copy
  (`publish.restore_entry`) before the swap.
- Docs: least-privilege token guidance, stewardship rule and sign-in in `DOCKER_DEPLOYMENT.md`;
  `.knowledge/architecture/self-hosted-stack.md`; `docker/smoke.sh` checks 401s and, with credentials,
  signed-in reads.

## Validation

- pytest 743 passed (new `tests/unit/test_stewardship.py`, 14 tests); flake8 clean; black clean on
  changed files; mypy: only the pre-existing missing `types-PyYAML` stub locally.
- `npm run validate`: 28 files, 256 tests passed (new `frontend/tests/Stewardship.test.jsx`); build OK.
- nginx verified by config test only (Docker not available locally): post-deploy check required.

## Post-deploy (pending)

Back up `registry.db` first (the worker also keeps `registry.db.pre-v7.bak`); deploy; confirm the
inventory drops to the eligible set; signed-out browser and `curl /data/status.json` get sign-in/401;
`docker/smoke.sh` with admin credentials passes; sign in again once (cookie path changed);
github-stats.makeboldspark.com unchanged.
