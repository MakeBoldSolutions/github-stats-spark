---
id: ps-005
title: Private and client data boundary
status: proposed
order: 85
depends_on: [ps-004]
blockers: []
delivery: []
---

# ps-005: Private and client data boundary

## Outcome

Private repositories, security findings, and client-identifying data can be stored and viewed in the
self-hosted app by the authenticated administrator on the trusted LAN, and cannot reach GitHub Pages, Git
history, or public reports.

## Current Reality

Constitution v1.2.0 Principle VII permits private and client data only in the authenticated self-hosted
mode; Principle II still governs the public CLI and Pages. Collection still defaults to
`exclude_private=True`, and `is_private` is captured per repository. Since ps-024 nothing commits `data/`
or `docs/`: the worker builds an allowlisted Pages export (`src/spark/pages/`) that drops private and
unknown-visibility repositories and every client, project, application and classification field, and a
test enforces it; that covers the Pages half of the boundary. Authentication from ps-004 protects the
admin API only: every `/data/` file, including `portfolio.json` and the ps-011 `data/sites/sites.json`, is
served without sign-in on the trusted LAN.

## Scope and Independence

In scope: implementing constitution Principle VII (v1.2.0, amended 2026-11-16: private/client data only in
explicit self-hosted mode; Pages and CLI stay public-only; time-based refresh permitted for security and
monitoring data); per-source/repo
"include private" off by default; private and client data confined to the server data root, with the Pages
build and public exports unable to read it (enforced by test); the whole app requires authentication when
such data exists; log-redaction and secret-handling checks; least-privilege token guidance; client
data-scope checks on every query so per-client access can be added later.

Out of scope: roles or client logins, internet exposure, public TLS.
Standalone: opt-in; default behavior unchanged. Must ship before client-owned data or reports are stored.

## Future Health

One visibility/scope check at the data boundary rather than scattered filters. Keep internal-CA TLS possible.

## Dependencies and Decisions

Open: LAN HTTP vs internal TLS; whether private names appear in notifications/reports.

## Completion Expectations

A private repository appears only after login; a test and a tracked-file scan show no private or client data
in Git, `docs/`, or the Pages artifact; unauthenticated requests get 401; secrets absent from logs and images.
