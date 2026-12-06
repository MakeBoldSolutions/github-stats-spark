---
id: ps-012
title: Lighthouse audits
status: proposed
order: 910
depends_on: [ps-011]
blockers: ["Deferred 2026-12-06: outside the public portfolio stewardship roadmap; revisit only on a demonstrated stewardship need", "Developer decision: accept Chromium/Node image and host resource budget"]
delivery: []
---

# ps-012: Lighthouse audits

> **Deferred 2026-12-06.** Comprehensive Lighthouse monitoring is outside public stewardship. Lightweight documentation and demonstration link checks move to ps-028.

## Outcome

Each registered website is audited weekly for mobile and desktop with Lighthouse running locally in
Docker, and the platform shows scores, key lab metrics, history, and regressions, alongside a current
screenshot of each site.

## Current Reality

Lighthouse CI is configured only for this project's own frontend (`frontend/scripts/lighthouse.mjs`);
nothing audits registered sites. `screenshot.py` can capture repository homepage sites with Playwright, but
only from a local CLI run with `--capture-screenshots`: the worker image excludes Playwright, so the server
captures none and none are published (the ps-024 Pages export would copy one only if a repository pointed to
it). Registered application environments have no screenshots.

## Scope and Independence

In scope: a separate browser-capable worker image, serialized audits (concurrency 1), mobile and desktop
profiles; stored performance, accessibility, best-practices, SEO scores, LCP, CLS, TBT, Speed Index;
Lighthouse version, settings, environment, and timestamps; selected full reports retained with a size
budget; regression detection against a rolling baseline; history chart per site. Results are labelled
laboratory data; TBT is not presented as INP. Website screenshots: on each audit run, a desktop and a
mobile screenshot of every registered production environment, captured in the same browser image
(reusing `screenshot.py` where it fits), shown as the site's thumbnail in the Sites view with the capture
time, and kept with a small history under the artifacts volume within the size budget.

Out of scope: field data (ps-017), authenticated pages, auto-fixing, visual regression (comparing
screenshots between runs), and publishing these screenshots to Pages.
Standalone: adds performance monitoring on top of ps-011.

## Future Health

Browser image is shared with Playwright (ps-014). Reports stored under the artifacts volume with
retention and backup coverage.

## Dependencies and Decisions

Depends on ps-011 targets and SSRF guard. Open: image size on the i7-3770 host, run window, retention.
Lab variance means thresholds should use baselines, not single runs.

## Completion Expectations

A scheduled audit stores both profiles with provenance; two runs on an unchanged site stay within a
documented variance band; a deliberately degraded page triggers a regression flag; audits never run
concurrently; each production environment shows a dated desktop and mobile screenshot, a failed capture
is shown as unavailable rather than keeping a stale image unlabelled, and only SSRF-guarded registered
targets are captured; pytest covers parsing, regression logic, and screenshot retention.
