---
id: ps-026
title: Functional assurance evidence
status: proposed
order: 220
depends_on: [ps-010]
blockers: []
delivery: []
---

# ps-026: Functional assurance evidence

## Outcome

For each eligible repository the workbench shows whether its core function is protected: what the
repository is for, whether meaningful tests exist and actually run in CI on pull requests and the default
branch, the latest test result and its age, and what is missing. Each fact carries an honest validation
state, so the administrator knows which repositories can take a dependency update safely and which need
stronger tests first.

## Current Reality

`has_tests` means a tests folder exists and `has_ci_cd` means workflow files exist
(`cache_refresh_metadata.py`, `cache_refresh_content.py`). Nothing records whether tests ran, passed or how
recently. The 2026-12-06 survey (`ops/repo-upkeep/survey.json`) found that in about ten public
repositories the only check on pull requests is a secret scan, that several workflows run only on push or
behind path filters, and that a passing "CI" result was mistaken for a build during manual cleanup.
Repositories' own smoke checks (for example a production synthetic check) exist in a few places.

## Scope and Independence

In scope: per repository, the administrator records the core function and the expected validation approach
for its kind (library, API, web application, static site, game, educational example), or marks validation
not applicable; collected evidence from ps-010 runs and checks classifies each workflow job as build, test,
smoke, security scan, deploy or other, by declared mapping first and documented name heuristics second,
with the basis shown; whether tests run on pull requests and on the default branch; latest test result,
time and staleness against the ps-020 policy when present (a fixed default until then); coverage figures
when a repository publishes them; states passed, failed, missing, unverified, unavailable, unauthorized,
unsupported, stale, not applicable. A finding names repositories whose required checks do not include
both a successful build and passing unit tests: the auto-merge gate (decided 2026-12-06) allows automatic
merging only where they do.

Out of scope: running repository code or tests on the server; writing tests (ps-027 generates prompts);
coverage targets; deciding merges.
Standalone: an assessment view useful before any inbox exists.

## Future Health

Keep the job classification declarative and overridable per repository. Store evidence, then conclusions,
so policy changes re-evaluate without re-collecting. Leave room for an isolated test runner later without
assuming one.

## Dependencies and Decisions

Prerequisite: ps-010 (runs and checks). Open: where the per-repository baseline lives (registry fields, or a
small file in each repository that the workbench reads; recommend the registry first); whether to read
JUnit or coverage artifacts now or only job conclusions (recommend conclusions first).

## Completion Expectations

A repository whose only pull request check is a secret scan shows tests "missing" on pull requests, never
"passed"; a successful build without a test job never reads as tested; a test result older than policy is
"stale"; the recorded core function and the basis for each classification are visible; the list of
auto-merge repositories without tests in their required checks matches GitHub; tests cover classification
and every state.
