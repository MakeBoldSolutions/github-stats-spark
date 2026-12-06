---
title: Public GitHub Pages export boundary
type: architecture
appliesTo:
  - src/spark/pages/
  - .github/workflows/publish-pages.yml
---

# Public GitHub Pages export boundary

After a successful collection the worker publishes every enabled source to GitHub Pages
(`src/spark/pages/publisher.py`): build the export, check it, push it to the `pages-data` branch, then
request the `publish-pages.yml` deploy. A failed publish never fails the collection; it is reported in
status and retried after the next collection.

## The export is an allowlist

`src/spark/pages/export.py` writes only the fields it names (`REPOSITORY_FIELDS` and the sections it
rebuilds); anything else the collector adds is dropped and reported until someone decides it is safe.
It writes `data/sources.json`, each source's `repositories.json`, its SVGs, and only the screenshots a
published repository uses.

- Private repositories, and any of unknown visibility, are dropped with everything about them.
- Security findings never leave the server: alert counts become a "not published" state and the
  attention score is recomputed without them. `security/dependabot.json` and `sites/sites.json` are not
  exported.
- Client, project, application and classification data are not read: `portfolio.json`, `status.json`
  and the registry are never inputs.

## The check refuses what must not be published

`src/spark/pages/check.py` scans the built tree and refuses forbidden files (`portfolio.json`,
`status.json`, `.releases`, backups, databases, keys, `.env`), forbidden keys and alert counts. An export
that fails the check is not pushed. `tests/unit/test_pages_export.py` enforces both the allowlist and the
check (constitution Principles II and VII).
