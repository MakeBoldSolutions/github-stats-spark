# ps-024 Public multi-source GitHub Pages

**Status**: Complete (merged a58a30f, follow-up 45c50c0; deployed and confirmed 2026-12-04)

## Intended outcome
Every enabled user, organization and repository source is published to
github-stats.makeboldspark.com. The self-hosted worker collects and validates, builds an
allowlisted public export, pushes it to `pages-data`, and `publish-pages.yml` deploys it.

## Decisions (developer, 2026-12-04)
- All enabled sources are public; no per-source opt-out.
- The server publishes (not a separate Actions collection); constitution amended to v1.3.0
  (Principle VII, Public export) in 54d3dfe.
- Fine-grained token, Contents: write on this repository only, stored as an admin connection.
- Pages source switches from `/docs` on main to GitHub Actions; `docs/` is no longer committed.
- Alert counts are not published (security findings stay on the server); the attention
  score is recomputed without them.

## Post-deploy obligations (stage: post-deploy, evidence_class: deployed)
1. Before merging: Settings → Pages → Source: **GitHub Actions** (the live site keeps serving
   until the first workflow deployment).
2. After merging: back up the registry, redeploy the stack in Portainer.
3. Create the fine-grained token; add it in Admin → Tokens as `pages`; set
   `SPARK_PAGES_REPOSITORY=MakeBoldSolutions/github-stats-spark` and
   `SPARK_PAGES_CONNECTION=pages` in the stack; restart the worker.
4. Evidence: `status.json` `pages.outcome` is `published`; the "Publish GitHub Pages" run
   succeeds; each of the five `?user=<slug>` pages and `/data/sources.json` load on the live
   site; `/data/portfolio.json` and `/data/status.json` return 404; a repository's security
   panel shows "not published".

## Post-deploy evidence (2026-12-04)
All obligations above met: Pages source set to GitHub Actions before merge; registry backed up and stack
redeployed; `pages` connection stored; `status.json` `pages.outcome` = `published` (5 sources, 38 repositories,
74cae39); Publish GitHub Pages deployed on the worker's dispatch; all five `?user=` dashboards and
`/data/sources.json` live; `/data/portfolio.json` and `/data/status.json` 404; security "not published".
