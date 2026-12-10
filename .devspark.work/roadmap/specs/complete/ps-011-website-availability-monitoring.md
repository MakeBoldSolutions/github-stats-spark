---
id: ps-011
title: Website registry and availability monitoring
status: complete
order: 60
depends_on: [ps-003]
blockers: []
delivery: ["branch 005-work-ps-011-website-registry", "PR #11", "commit ea154ad", "commit f140108", "merge f9cad45"]
---

# ps-011: Website registry and availability monitoring

## Outcome

The administrator registers applications' environments (production, staging, dev) with URLs and sees
availability, response time, redirect behavior, TLS expiry, uptime percentages, and incidents, per
application, client, and portfolio.

## Current Reality (before delivery)

No uptime or TLS monitoring existed. `web_scraper.py` and `screenshot.py` inspect repository websites for
display signals only. The domain model had no environment/URL records.

## Scope and Independence

In scope: environment registration on an application (Admin → Sites); a worker check on its own thread
(default five-minute interval, configurable, bounded concurrency, timeouts); recorded status code, timing,
redirect chain, TLS expiry, and failure class (DNS, blocked, connect, TLS, timeout, HTTP error, too many
redirects); incidents, recovery, and observed uptime; a Sites section that follows the scope selector;
retention with compaction.

Safety: only registered targets; an SSRF guard rejecting private, loopback, link-local, shared, metadata
and private-network names, re-validated on every DNS answer and every redirect, with the connection pinned
to the checked address; no credentials sent.

Out of scope: Lighthouse and screenshots (ps-012), authenticated checks (ps-014), notifications (ps-008),
publishing site data to the public Pages export.

## Future Health

Environments belong to applications, so later check types (Lighthouse, smoke) bind to the same entity.
Uptime is labelled "observed from this host", not an SLA. Environments are paused or retired, never
deleted, so history stays. `SPARK_SITES_INTERVAL=off` disables the checks.

## Dependencies and Decisions

Developer decisions, 2026-12-05 (defaults accepted): probes run from the home server only; default interval
5 minutes (minimum 1), timeout 10 s, concurrency 4; up = final response 2xx or 3xx within the timeout; an
incident opens after 2 consecutive failures and closes on the first success; certificates flagged at 21
days (warning) and 7 (critical); raw checks kept 30 days, daily summaries and incidents indefinitely.
Time-based checks are permitted by constitution Principle VII (v1.2.0). The check uses urllib3 directly
(already present through `requests`, now declared) rather than `httpx`, so the connection can be pinned.

## Completion Expectations

Met in code and tests (merged 2026-12-05): pytest covers failure classification, uptime and incident math,
the SSRF guard at registration, after DNS and after redirects, certificate levels and retention; vitest
covers the Sites section's visibility and scope. A scratch run against real sites showed up, a redirect to
HTTPS, a DNS failure with an incident after two failures, and 192.168.1.197 refused at registration.

Deployed: the server ran e541547, which includes it, before the 2026-12-05 redeploy at e9833bf; registry
migration 5 is applied. Still to confirm on the server: a stopped test site is reported down with the correct
failure class, opens an incident and recovers; registering `http://localhost/` or an internal IP is refused.

## Later Work

[ps-029](ps-029-repository-homepage-monitoring.md) (2026-12-09) builds on this item. It registers each
stewarded repository's homepage automatically, adds Check now for a down site, and links sites and
repositories in both directions. Hand registration is unchanged.
