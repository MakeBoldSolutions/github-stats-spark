---
id: ps-026
title: Functional assurance evidence
status: complete
order: 220
depends_on: [ps-010]
blockers: []
delivery: ["branch 012-work-ps-026-functional-assurance", "commit 8b0f61d", "merge 20c84b6"]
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

## Delivery (2026-12-06)

- `src/spark/maintenance/assurance.py` classifies every pull request and default-branch check as build,
  test, smoke, security, deploy or other (declared job kinds first, then conservative rules on the job's
  own name; a workflow name counts only when declared) and keeps the basis; `baseline.py` stores each
  repository's core function, kind, validation approach or not applicable, and job-kind overrides
  (migration 10). The collector adds the default branch head commit's checks and `autoMergeAllowed` to the
  existing query. The worker writes `maintenance/assurance.json` after each refresh and re-assesses from
  stored evidence within seconds of a baseline change.
- Maintenance → Functional assurance table (filters, CSV, checks with their basis); baseline editor in
  Admin → Repositories (`GET/PUT /api/baselines`, sign-in and CSRF); the file stays under `/data/` and is
  refused by the Pages check.
- Decisions: evidence is job conclusions only (no JUnit or coverage artifacts); stale after 30 days until
  ps-020; registry, not a file per repository, holds the baseline.
- Live read before merge: KeyPressCounter tests missing on pull requests (GitGuardian only) and on main;
  DataSpark `build-test` failed on main; github-stats-spark gate met once `validate: build, test` is
  declared; Texecon gate gap (required check builds only).
- Review fix (2026-12-07): a skipped or neutral test job had read as "passed" because the pull request
  rollup's passing set was reused; a test result now passes only when a test job succeeded, otherwise it
  is "unverified" with the reason. The merge also left `main` failing CI (black 26.12 formatting of
  `pulls.py`), which blocked every Dependabot update in the 2026-12-07 trial run; reformatted.
- Deployed 2026-12-09 with the stack redeploy that brought ps-029.
- Open: post-deploy evidence (gate findings match the repositories' rulesets, secret-scan-only repositories show tests missing); declare `validate: build,
  test` for github-stats-spark and record baselines for the Core repositories.
