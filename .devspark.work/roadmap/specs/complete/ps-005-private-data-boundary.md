---
id: ps-005
title: Stewardship boundary and protected workbench data
status: complete
order: 200
depends_on: [ps-004]
blockers: []
delivery: ["branch 010-work-ps-005-stewardship-boundary", "commit 2f3423d", "merge f499860"]
---

# ps-005: Stewardship boundary and protected workbench data

## Outcome

The workbench knows exactly which repositories it stewards: public, non-archived repositories of the
configured owners, with public forks included only when the administrator marks them intentional. Every
view, finding, measure and export uses that one rule. Its generated data and administrative operations are
reachable only after sign-in, and a failed or partial collection can never replace the last good public
portfolio.

## Current Reality

Collection excludes private, archived and forked repositories by default (`exclude_private`,
`exclude_archived`), and the Security collector skips private repositories. But discovery stores private and
archived repositories in the registry and `portfolio.json` lists them (45 repositories against 38
collected); the Security collector and its export include archived repositories' alerts; there is no way to
keep an intentional fork. Authentication (ps-004) guards `/api/` only: every `/data/` route, including
`portfolio.json` and `data/sites/sites.json`, is served without sign-in (`docker/nginx.conf`). The Pages
export is allowlisted and checked (ps-024), and publishing runs after a successful collection; whether a
collection where some sources fail can publish a reduced portfolio is unverified.

Refocused 2026-12-06 from "Private and client data boundary": storing private repositories and client data
is no longer in scope.

## Scope and Independence

In scope: one eligibility rule applied at the data boundary (registry queries, collection, Security,
history measures, exports) with configurable owners; archived repositories produce no alerts, findings or
health measures and may appear only in a separate historical list; private repositories are neither
collected nor listed even when the token can read them; a per-repository "include fork" choice; each
excluded repository visible to the administrator with its reason so nothing disappears silently;
sign-in required for generated data routes, with the public export the only unauthenticated output;
least-privilege token guidance (public read, plus the Pages publish token limited to this repository);
publication refuses to replace the live site after a failed or partial collection; log and secret checks.

Out of scope: private or client repository support, roles, client logins, internet exposure, public TLS.
Standalone: narrows and protects existing behavior; no later item is needed to make it whole.

## Future Health

One eligibility function, not scattered filters, so every later item counts the same set. Keep stored
private data, if any, removable by migration rather than leaving it orphaned. Keep internal-CA TLS possible.

## Dependencies and Decisions

Delivered prerequisites: ps-003, ps-004, ps-024. Decided 2026-12-06: forks are excluded by default and
included on demand; sign-in for the whole local dashboard; private rows removed by migration; the archived
historical list comes later, with the public site work (ps-028). Still open: whether the LAN dashboard
needs internal TLS.
Constitution: no amendment needed (Principle VII permits more than this scope uses).

## Completion Expectations

A private or archived repository reachable by the token appears in no view, measure or export, except an
archived repository in the historical list; a fork appears only when marked; excluded repositories are
listed with reasons for the administrator; unauthenticated requests to generated data get 401 while the
Pages export is unaffected; a collection with a failed source leaves the published site unchanged; tests
cover each rule.

Met in code and tests (merged 2026-12-06): one eligibility function (`src/spark/registry/eligibility.py`)
used by `portfolio.json`, the Dependabot collector and export, and collection runs; discovery never stores
a private repository and forgets one that turned private; migration 8 adds the per-repository fork choice;
the administrator's repository list gives each exclusion reason; nginx `auth_request` puts `/data/` and
`/output/` behind sign-in, the dashboard redirects to sign-in on 401 and the service worker no longer caches
generated data; a failed source's folders are restored from the published copy before publishing (a gap
found by the new test and fixed). pytest 743 and vitest 256 passed; least-privilege token guidance in
`DOCKER_DEPLOYMENT.md`.

Deployed 2026-12-06 at f499860 after a verified registry backup (`registry-20261206T201622Z.db`);
migration 8 applied (no private rows were stored); 38 of 45 repositories stewarded (7 forks excluded); the
first collection published 5 sources and 38 repositories; signed out, `/data/` and `/output/` answer 401,
`/healthz` and `/api/health` 200; github-stats.makeboldspark.com unchanged. Still to confirm: a signed-in
browser session and `docker/smoke.sh` with administrator credentials.
