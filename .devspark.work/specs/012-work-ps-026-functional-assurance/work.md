# Work: ps-026 Functional assurance evidence

**Status**: Complete

## Intended outcome

For each stewarded repository the workbench shows whether its core function is protected: what it is
for and how it should be validated, whether tests actually run on pull requests and on the default
branch, the latest test result and its age, and what is missing, each with an honest validation state
and the basis for it. The administrator can see which repositories can take a dependency update safely
and which need stronger tests first.

## Acceptance evidence

- pytest, classification: each check or job is classified as build, test, smoke, security scan, deploy
  or other (a job may be more than one, e.g. "Build and test"); a mapping the administrator declares for
  the repository wins over the name rules; the basis (declared or which rule) is kept with the result;
  an unmatched name is "other", never "test".
- pytest, states: passed, failed, missing, unverified, unavailable, unauthorized, unsupported, stale,
  not applicable are distinct. A repository whose only pull request check is a secret scan shows tests
  "missing" on pull requests, never "passed"; a successful build with no test job never reads as tested;
  a default-branch test result older than 30 days is "stale"; a repository marked "validation not
  applicable" shows that, not "missing"; a repository that could not be read shows unavailable or
  unauthorized with its reason, keeping its last good evidence.
- pytest, auto-merge gate: a finding names every repository that allows automatic merging (or has the
  Dependabot auto-merge workflow) whose required checks do not include both a build and a test job.
- pytest, evidence then conclusions: stored evidence is re-assessed without re-collecting when a mapping,
  baseline or the stale threshold changes.
- Registry: the per-repository baseline (core function, kind, validation approach or not applicable,
  job-kind overrides) is stored in the registry and edited from Admin → repositories; changes need the
  admin session and CSRF like other admin writes.
- vitest: a "Functional assurance" table in the Maintenance section, one row per stewarded repository
  with core function, tests on pull requests, tests on the default branch, latest result and age, gate
  finding, and the basis on hover or expand; filter, sort, CSV export; follows the scope selector.
- Local-only: the assessment stays under `/data/` (signed in) and is never added to the Pages export.
- Verify shape: external contract (GitHub check runs on the default-branch head commit) → one live read
  against real repositories before merge. Deployed state → post-deploy (stage: post-deploy,
  evidence_class: deployed): registry backup first; the gate finding list matches the repositories'
  rulesets on GitHub; KeyPressCounter-like secret-scan-only repositories show tests missing.

## Exclusions

Running repository code or tests on the server; downloading JUnit or coverage artifacts (coverage
figures deferred); writing tests (ps-027 prompts); coverage targets; deciding merges; per-lifecycle
staleness policy (ps-020); anything public (ps-028); reading workflow YAML triggers.

## Operating assumptions

Single administrator; trusted LAN; self-hosted stack; stewarded repositories from the eligibility rule;
read-only collection tokens (Actions and Checks read, already needed for ps-010).

## Material decisions (developer, 2026-12-06)

- Baseline and job-kind overrides live in the registry (not a file per repository).
- Evidence is job results only (conclusion per classified check/job); no artifact downloads.
- Stale after 30 days until ps-020 sets per-lifecycle policy; stale never reads as failed.
- Shown in the Maintenance section beside Pull requests; baseline edited from Admin → repositories.
- Basis (local evidence): ps-010 stores each pull request's checks (job name, workflow, result) and the
  latest default-branch run per workflow (workflow-level only). Default-branch jobs are added by reading
  the default-branch head commit's check runs in the existing per-repository query, not a call per run.
  `ops/repo-upkeep/survey.json` (2026-12-06): 10 public repositories run only GitGuardian on pull
  requests, 6 run nothing; names such as `validate`, `check`, `Code Quality & Testing` are ambiguous, so
  declared mappings come first and name rules are documented and conservative.
- Domain invariant: missing or unclassifiable evidence is never shown as a pass; every conclusion traces
  to stored evidence (check, SHA, time) and a stated basis.

## Delivery (2026-12-06)

- Backend: `src/spark/maintenance/assurance.py` (classification, states, gate, export
  `maintenance/assurance.json`), `baseline.py` (registry baseline, validated), migration 10 (head-commit
  checks, auto-merge setting, `functional_baseline`), collector reads the default branch head commit's
  checks and `autoMergeAllowed` in the existing query, admin routes `GET/PUT /api/baselines`, worker
  writes the assessment after each refresh and re-assesses within seconds of a baseline change.
- Frontend: Functional assurance table in the Maintenance section (tiles, filters, CSV export, checks with
  their basis), baseline editor in Admin → Repositories.
- Decision during implementation: name rules read the job's own name only; a workflow's name counts only
  when declared, and a workflow whose name merely suggests tests reads "unverified". Basis: the live read
  showed Texecon's "Build Collage Studio Test Installer" workflow counted as tests passed.
- Live read (real token, before merge): KeyPressCounter tests missing on pull requests (only GitGuardian)
  and on main (build, deploy only), build passed, gate not applicable; DataSpark `build-test` failed on
  main and pull requests, gate met; github-stats-spark gate gap until `validate: build, test` is declared,
  then met with tests passed on main and 30 of 30 pull requests; Texecon gate gap (required check builds
  only).
- Gates: pytest 796 passed (28 new); black (two files already unformatted on main untouched), flake8 clean;
  mypy only the existing yaml stub errors; vitest 30 files / 271 tests; lint, format and build pass.
- Knowledge and guide updated: `self-hosted-stack.md` (Functional assurance), `DOCKER_DEPLOYMENT.md`.
- Post-deploy evidence still to collect (see Acceptance evidence).

## Next useful action

Commit, merge and deploy; declare `validate: build, test` for github-stats-spark and record baselines;
then collect the post-deploy evidence.
