---
id: ps-024
title: Public multi-source GitHub Pages
status: complete
order: 59
depends_on: [ps-021, ps-022]
blockers: []
delivery: ["branch 003-work-ps-024-public-multi", "PR #9", "commit 54d3dfe", "commit cdfa9c8", "commit 428a473", "merge a58a30f", "follow-up PR #10", "merge 45c50c0"]
---

# ps-024: Public multi-source GitHub Pages

## Outcome

The public site (github-stats.makeboldspark.com) shows every enabled user, organization and repository
source, not only the repository owner. The self-hosted stack collects and validates; GitHub only builds and
serves an allowlisted public export, so the public site and the server show the same collection.

## Current Reality (before delivery)

A weekly GitHub Actions workflow (`generate-stats.yml`) collected the repository owner alone and committed
the built site to `docs/` on `main`, which Pages served. `docs/data/users/markhazleton/` was still published
from July 2026 with nothing refreshing it. The server already collected five sources every 6 hours but had
no path to Pages, and its per-source data carries Dependabot alert counts the Actions token never could.

## Scope and Independence

In scope: after each successful collection the worker builds a public export (each enabled source's
repositories, SVGs, screenshots of published repositories, and a `data/sources.json` index) from an
allowlist; a standalone check refuses any tree holding alerts, client or classification data, private
repositories, `portfolio.json`, `status.json` or credentials; the export is pushed to a `pages-data` branch
with a repository-scoped token from an admin connection; a dispatch triggers `publish-pages.yml`, which
builds from `main`, re-checks the built site and deploys. The public dashboard gains a source switcher;
`?user=<slug>` keeps working. `generate-stats.yml` and the committed `docs/` are retired.

Out of scope: per-source opt-out (all enabled sources are public), publishing security findings, private or
client data (ps-005), and any change to the self-hosted dashboard.

## Future Health

Off unless `SPARK_PAGES_REPOSITORY` is set, so the stack runs without it. A field the collector adds later
is left out of the export until it is allowlisted. When the server is down the site keeps the last export.

## Dependencies and Decisions

Developer decisions, 2026-12-04: every enabled source is public, with no opt-out; the self-hosted worker
publishes (no separate Actions collection, one source list); a fine-grained token limited to this repository
with Contents: write, stored as an admin connection; Pages source switched from `/docs` to GitHub Actions
and `docs/` no longer committed; alert counts are not published and the attention score is recomputed
without them. Constitution amended to v1.3.0 (Principle VII, Public export; 54d3dfe).

## Completion Expectations (met 2026-12-04)

The worker published 5 sources and 38 repositories to `pages-data` (74cae39 after redeploy of 45c50c0); the
Publish GitHub Pages workflow deployed on the worker's dispatch; the live site serves all five sources with
the switcher; `/data/portfolio.json` and `/data/status.json` return 404; no repository is private and every
alert count is zero with security "not published". A repository that turns private takes its screenshot
with it (428a473). Follow-up PR #10: sign-in reports encryption availability, pasted tokens are trimmed, and
`opentelemetry-api` is held below 1.46.0 (it breaks FastAPI 0.165.1).
