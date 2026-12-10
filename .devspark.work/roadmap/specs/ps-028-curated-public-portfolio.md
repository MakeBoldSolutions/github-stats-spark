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

The public site keeps its current landing page (a portfolio summary and the list of repositories), and each
project in it gains a clear description, portfolio role, lifecycle, technologies, working documentation and
demonstration links, its latest relevant release, and evidence-backed build and test indicators with their
dates, so a visitor understands what each project is, whether it works and how it is managed.

## Current Reality

The public site (ps-024, github-stats.makeboldspark.com) opens on a summary and repository list per source,
with statistics and an attention score without the security component. The export is allowlisted and
checked; classifications, lifecycle and curated text are not published. Registered site URLs are probed
(ps-011). Since ps-029, each repository's GitHub homepage, or its Pages address, is probed automatically
and tied to the repository, but that availability stays server-only. Documentation links are not probed.
Each repository's figure age (`figures_fetched_at`, 2026-12-07) is already published. Publishing runs after
each successful collection.

## Scope and Independence

In scope: administrator-curated public fields (display name, description, documentation and demonstration
URLs) published with role, lifecycle and technologies from ps-020; latest release; last successful build and
last test run with their validation states from ps-026, shown as dated evidence and never as claims;
documentation and demonstration links checked through the ps-011 probe, reusing ps-029's
homepage environments and their repository relation for demonstration links, with a broken link shown
honestly or withheld (a public availability field needs its own allowlist entry); the attention score removed from the public site and replaced by those per-pillar indicators
(it stays an internal ranking in the workbench); filtering the repository list by role, technology and lifecycle; the summary counting role and
lifecycle; visible data freshness. The landing page layout and per-source dashboards stay. Every new field is
added to the export allowlist and covered by its test.

Out of scope: a new catalog page or redesign; vulnerability detail or alert counts; internal notes; client
associations; private or archived repositories (except an optional historical list from ps-005); Lighthouse
audits (deferred ps-012); analytics.
Standalone: improves the public site without later items.

## Future Health

Additive fields; preserve the existing public JSON contract. Keep curation data in the registry so it is
backed up with the rest.

## Dependencies and Decisions

Prerequisites: ps-020 (role and lifecycle), ps-024 (export), ps-026 (evidence states). Decided 2026-12-06:
the current landing page stays, and the public attention score is replaced by per-pillar indicators.

## Completion Expectations

Every published repository shows role, lifecycle and description, and no attention score; one with no test evidence shows "not
verified" rather than a pass; a broken demonstration link is never shown as working; the export check fails
on any field outside the allowlist; a failed collection leaves the previous site published; the site needs
no backend at runtime; tests cover the new fields and the boundary.
