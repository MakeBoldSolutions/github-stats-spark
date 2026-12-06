---
id: ps-028
title: Curated public portfolio showcase
status: proposed
order: 250
depends_on: [ps-020, ps-024, ps-026]
blockers: []
delivery: []
---

# ps-028: Curated public portfolio showcase

## Outcome

The public site presents the portfolio as a curated software catalog: featured Flagship projects first, each
project with a clear description, category, technologies, lifecycle, working documentation and
demonstration links, latest relevant release, and evidence-backed build and test indicators with their
dates, so a visitor understands what each project is, whether it works and how it is maintained.

## Current Reality

The public site (ps-024, github-stats.makeboldspark.com) shows per-source dashboards, statistics and an
attention score without the security component. The export is allowlisted and checked; classifications,
lifecycle and curated text are not published. Registered site URLs are probed (ps-011) but repository
documentation and demonstration links are not. Publishing runs after each successful collection.

## Scope and Independence

In scope: curated public fields set by the administrator (display name, description, featured flag,
documentation and demonstration URLs), published with presentation class, lifecycle, technologies and
category from ps-020; latest release; last successful build and last test run with their validation states
from ps-026, shown as evidence with dates and never as claims; documentation and demonstration links
checked through the ps-011 probe, with a broken link shown honestly or the link withheld; search, filter and
navigation by category, technology and lifecycle; visible data freshness; the existing source dashboards
kept. Every new field added to the export allowlist and covered by its test.

Out of scope: vulnerability detail or alert counts, internal notes, client associations, private or
archived repositories (except an optional historical list from ps-005), Lighthouse audits (deferred ps-012),
analytics.
Standalone: improves the public site without later items.

## Future Health

Additive fields; preserve the existing public JSON contract. Keep curation data in the registry so it is
backed up with the rest.

## Dependencies and Decisions

Prerequisites: ps-020 (classes and lifecycle), ps-024 (export), ps-026 (evidence states). Open: whether the
catalog replaces the current landing page or sits beside it (recommend catalog as landing page, dashboards
one click away); whether attention scores stay public (recommend removing them from the public site).

## Completion Expectations

Every published project shows class, lifecycle and description; a project with no test evidence shows
"not verified" rather than a pass; a broken demonstration link is never shown as working; the export check
fails on any field outside the allowlist; a failed collection leaves the previous catalog published; the
site needs no backend at runtime; tests cover the new fields and the boundary.
