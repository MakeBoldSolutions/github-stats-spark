---
id: ps-029
title: Repository homepage monitoring and site navigation
status: complete
order: 62
depends_on: [ps-003, ps-011]
blockers: []
delivery: ["PR #38", "commit c822109", "commit ce5bd57", "merge 833072b", "PR #39", "commit 45cf68c", "merge ab32d37"]
---

# ps-029: Repository homepage monitoring and site navigation

## Outcome

Every stewarded repository's public website is checked for availability without being registered by
hand. The administrator can confirm on demand that a down site has recovered, and can move between a
site and its repositories in both directions.

## Current Reality (before delivery)

ps-011 checked only environments the administrator registered under Admin → Sites, each attached to an
application. Discovery did not keep a repository's GitHub homepage or Pages setting, so a repository's
website went unmonitored unless someone added it by hand. A down site could only be confirmed as
recovered at the next scheduled check (up to 5 minutes later). The Sites table named client, project and
application but not repositories, and a repository's details said nothing about its monitored sites.

## Scope and Independence

In scope:
- **Check now.** A down site in the Sites view can be checked on demand
  (`POST /api/environments/{id}/check`, admin session). It runs the same SSRF-guarded probe as the
  worker and is recorded like a scheduled check, so a success ends an open incident. Paused and retired
  environments are refused.
- **Homepage sync.** Discovery keeps each repository's GitHub homepage and Pages flag (migrations 11
  and 12). After each discovery the worker syncs them. A stewarded repository (not excluded, not
  archived, not a fork unless included) gets its public http(s) homepage as a production environment;
  when the homepage is blank and Pages is on, its `github.io` address is used instead.
- **Applications created when missing.** A repository with no application gets a project and
  application named after it, under its own client or its source's single client, and is linked to it.
- **Following GitHub.** An environment created from a homepage follows it: a changed homepage moves the
  URL on the same environment, so history stays, and a cleared homepage or a repository leaving
  stewardship retires it. It resumes when the homepage returns.
- **What the sync leaves alone:** hand-added environments are never changed; a homepage already
  monitored is not added twice (same host without `www.`, port and path, any scheme); an environment the
  administrator retired stays retired; github.com links and internal addresses are skipped and logged.
- **Navigation.** `sites.json` lists each environment's repositories. The Sites table has a Repositories
  column and a Repository filter, and a repository's details show its monitored websites with an
  "Open in Sites" link.

Out of scope: publishing site availability on the public Pages site (site data stays on the server, as
ps-011 decided); documentation-link checks (ps-028); Lighthouse (ps-012); authenticated checks (ps-014).
Standalone: ps-011's hand registration keeps working unchanged.

## Future Health

The homepage sync is one function (`sites/homepages.py`) run after discovery. It never raises for one
repository, and a failure is logged without stopping collection. Environments record their origin
repository and whether the sync retired them, so later checks can tell automatic records from manual
ones. ps-028 can use the same environment-to-repository relation for working demonstration links once
it allowlists a public field.

## Dependencies and Decisions

Builds on ps-003 (discovery, applications) and ps-011 (environments, probe, SSRF guard, incidents).

Developer decisions, 2026-12-08 and 2026-12-09:
- an unlinked repository with a homepage gets an application created automatically, rather than a
  suggestion to approve;
- homepage environments follow GitHub, as described above;
- navigation between a site and its repositories must work in both directions;
- GitHub Pages is the fallback when the homepage field is blank.

A one-off registry script, prepared on 2026-12-08, registers the twelve domains in the Cloudflare
account by hand, so they are not homepage-origin environments. The developer ran it on the server
on 2026-12-09.

## Completion Expectations

Met in code and tests (merged 2026-12-09, PRs #38 and #39).
- **pytest** covers:
  - the check endpoint: sign-in, CSRF, recovery ending the incident, and paused and unknown environments;
  - every sync rule: create and link, a linked application, no duplicate of a hand-added site, a moved
    URL, retire and resume, an administrator's retirement kept, an excluded repository, forks, archived
    repositories, github.com links, an internal address, and the Pages fallback;
  - discovery-to-sync end to end, and each site's repository list leaving excluded repositories out.
- **vitest** covers Check now and its messages, a checked row giving way to a newer export, the
  Repositories column and filter, and the Monitored websites section.
- pytest 823 and vitest 284 pass on `main`.

Deployed 2026-12-09: the developer ran Pull and redeploy of stack 3 from `main`. Afterwards, repository
homepages appeared as monitored sites, so migrations 11 and 12 applied and the sync ran after the first
collection. The one-off script registering the twelve Cloudflare domains was also run.

Still to confirm on the server:
- the `Homepage sites: N added` log line and any skipped repositories;
- no duplicate of a hand-registered domain;
- Check now on a down site records a check and, when the site is up, closes its incident;
- Admin → Sites marks homepage-origin environments.
