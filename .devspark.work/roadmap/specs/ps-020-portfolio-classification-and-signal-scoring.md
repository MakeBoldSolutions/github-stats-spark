---
id: ps-020
title: Repository lifecycle, curation and maintenance policy
status: proposed
order: 240
depends_on: [ps-005, ps-023]
blockers: []
delivery: []
---

# ps-020: Repository lifecycle, curation and maintenance policy

## Outcome

Every eligible repository has an intentional presentation class and lifecycle, set by the administrator,
and a maintenance policy that follows from them. The workbench shows, per repository, explainable
indicators for each trust pillar (security, functional integrity, usability, stewardship) against that
policy, never one opaque score, and lists repositories that need a lifecycle decision.

## Current Reality

ps-023 delivered administrator-defined domains with seeded Tier (Core, Supporting, Archive), Type,
Lifecycle (Active, Maintenance, Experiment, …) and Stack, assigned in Admin and exported in
`portfolio.json`. Assignments are partial and nothing reads them to set expectations. The attention score
(`unified_data_generator.py`, `ranker.py`) is one weighted number of security, pull request, dependency and
staleness signals and treats inactivity as a problem. An older classifier and signal score sit unmerged on
tag `archive/004-portfolio-intelligence` (df5c065).

Refocused 2026-12-06 from "Portfolio classification and signal scoring": automated tiering, signal scoring
and recovery of the archived classifier are retired.

## Scope and Independence

In scope: presentation values Flagship, Supporting, Reference, Experimental and lifecycle values Active,
Stable, Limited Support, Retirement Candidate, Archived on the existing domains (renaming or adding values,
migrating existing assignments, no new classification system); a small policy per lifecycle and
presentation (when a pull request counts as neglected, how fresh validation evidence must be, which pillars
apply, whether tests are expected); per-pillar indicators with reasons and evidence states, where missing
evidence shows as missing; a list of unclassified repositories and of Retirement Candidates with the facts
for a decision; archiving offered only as an explicit administrator action, never automatic.

Out of scope: automated tiering, signal or popularity scores, public display (ps-028), maintenance actions
(ps-027).
Standalone: classification and policy are useful on their own and feed later items.

## Future Health

Keep indicators pure functions of stored evidence and policy so ps-027, ps-028 and ps-008 reuse them.
Keep the attention score as a secondary ranking until a later change removes it; do not grow it.

## Dependencies and Decisions

Delivered prerequisites: ps-023; ps-005 for the eligible set. Recommended defaults: a pull request without
a disposition is neglected after 14 days (Active), 30 (Stable), 60 (Limited Support), 7 for security pull
requests; Core migrates to Flagship and Maintenance to Stable. Open: confirm the value names and defaults;
whether the policy is editable in the UI or a seeded table first. Indicators use ps-010 and ps-026 evidence
when present and show "missing" until then.

## Completion Expectations

Every eligible repository can be given both classes; existing assignments migrate without loss; an
unclassified repository is listed; changing a lifecycle changes the policy applied to it; each pillar
shows a reason and an evidence state, and missing evidence never reads as a pass; no repository is
archived without an explicit action; tests cover migration and policy evaluation.
