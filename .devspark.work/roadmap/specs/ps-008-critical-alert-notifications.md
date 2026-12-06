---
id: ps-008
title: Stewardship notifications
status: proposed
order: 260
depends_on: [ps-027]
blockers: []
delivery: []
---

# ps-008: Stewardship notifications

## Outcome

The administrator is told about stewardship work without opening the workbench: urgent findings are pushed
once when they appear, and a weekly digest summarizes what the next maintenance session should cover.

## Current Reality

No notification mechanism exists. ntfy is the approved channel. ps-007 detects new alerts; ps-011 detects
sites that stay down; ps-027 will produce prioritized findings.

Refocused 2026-12-06 from alert-only notices to actionable stewardship findings; a weekly digest is now in
scope.

## Scope and Independence

In scope: ntfy with server URL, topic and optional token in the encrypted secret store; urgent pushes for a
new critical or high alert on an eligible repository, a Flagship default-branch build failure, a Flagship
demonstration or documentation link that stays down, and a failed or stale public publication; a weekly
digest of open findings by priority with counts against the original baseline; de-duplication and recovery
notices; per-event switches; delivery failures never break collection. Disabled by default.

Out of scope: multiple channels, per-client routing, reports (deferred ps-018).
Standalone: inactive until configured.

## Future Health

One small sender interface. Notifications are derived from ps-027 findings, not computed separately.
Messages carry links and short facts, never secrets or vulnerability detail beyond severity and package.

## Dependencies and Decisions

Prerequisite: ps-027. Open: self-hosted or public ntfy server (public means the text leaves the LAN; the
repositories are public, so repository names are acceptable); digest day and time.

## Completion Expectations

An urgent finding yields exactly one push across repeated runs and a recovery notice when it clears; the
digest lists the same findings as the inbox; an unconfigured channel sends nothing; failures are logged and
shown in status; tests cover de-duplication, recovery, digest content and failure.
