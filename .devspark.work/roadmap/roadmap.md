# Roadmap: GitHub Stats Spark — Public Portfolio Stewardship

## Direction

**North star.** A professionally curated portfolio of trustworthy, intentionally managed public GitHub
repositories that shows software capability, architectural discipline, working software and responsible
stewardship. The public portfolio is the product; GitHub Stats Spark is the tool that achieves and
sustains it.

**Mission: Curate. Maintain. Validate. Showcase.**

The problem is not a lack of GitHub statistics. It is keeping a large public portfolio in good condition
without excessive manual effort: aging pull requests, unresolved dependency updates, builds and
demonstrations that may no longer work, and documentation that may be out of date all tell a visitor that
the software may not be trustworthy. GitHub Stats Spark must improve the actual condition of the
repositories, not only report on it.

**One codebase, two experiences.**

- **Local stewardship workbench** (private, self-hosted, Docker Compose under Portainer): discovers eligible
  repositories, collects evidence, assesses the four pillars below, prioritizes maintenance, records
  decisions and outcomes, and publishes the public portfolio. Private because it holds credentials,
  detailed findings and administrative operations, not because it manages private repositories.
- **Public portfolio showcase** (static GitHub Pages site, github-stats.makeboldspark.com): the current
  landing page (a portfolio summary and a list of repositories), enriched with each project's purpose,
  technologies, lifecycle, working links and evidence-backed build and test indicators. No backend,
  credentials or runtime connection to the server; the last good publication stays up when the server is
  offline.

**Four pillars of repository trust,** shown side by side and never folded into one opaque score:

| Pillar | Evidence |
| --- | --- |
| Security | Known vulnerabilities and their disposition, dependency currency, supported runtimes |
| Functional integrity | Builds, meaningful tests that actually run, regression protection, working deployments |
| Usability | Clear purpose, accurate README and install steps, working docs and demo links, licence |
| Stewardship | Intentional lifecycle, responsive pull request and issue handling, recorded decisions |

A secure but broken repository is no better than an insecure working one. Dependency and security work
succeeds only when the software still works; security and functional integrity are independent gates.

**What the product is not:** a digital operations platform, a private-repository asset manager, a
multi-tenant service, a replacement for GitHub, a universal test runner, a productivity or popularity
score, an indiscriminate dependency merger, a marketing-analytics or observability system, an
AI-dependent application, or a new codebase. Success is not measured by features shipped.

**Operating principles** (kept from the earlier direction): evidence first, with every finding tracing to
an observation and a timestamp; never hide missing data (*passed, failed, missing, unverified,
unavailable, unauthorized, unsupported, stale, not applicable* are distinct, and missing evidence is never
shown as a pass); GitHub is the system of record; local-first, no new recurring hosting cost, no mandatory
AI; maintainable by one trusted administrator; add dependencies only on demonstrated need.

### Eligibility rules

- **In active stewardship:** public, non-archived repositories owned by the configured owners
  (`markhazleton`, `MakeBoldSolutions`; configurable). Public forks are a lower priority: excluded by
  default and listed as excluded with the reason, and included on demand when the administrator chooses.
- **Discovered, never dropped silently:** every eligible repository is inventoried and assessed, whether or
  not it is featured. Hiding a repository from the showcase never removes it from maintenance findings.
- **Out of scope:** private repositories (never collected just because the credentials can read them),
  archived repositories (no maintenance findings, alerts, staleness or health measures; optionally shown
  in a separate historical list), client-internal and third-party repositories.

### Repository lifecycle and curation

Reuse the existing classification domains (ps-023); no parallel classification system. The values
describe a managed portfolio of products and their management state, not marketing value. Portfolio role
and lifecycle are separate choices.

- **Portfolio role** (the existing Tier domain): Core (products under full stewardship), Supporting
  (maintained applications, libraries and tools), Reference (examples kept for learning, maintained so they
  still build and run), Experiment (exploratory, with stated limits and minimal commitment).
- **Lifecycle:** Active (ongoing development), Stable (feature-complete; security and compatibility only),
  Limited Support (kept for a stated purpose and expectation), Retirement Candidate (needs a decision),
  Archived (outside stewardship).
- **Policies follow role and lifecycle:** a Stable repository needs no recent commits to be trustworthy;
  inactivity alone is never neglect; Core repositories carry the strictest validation expectations. One
  rule applies everywhere: a pull request not evaluated or updated for more than 14 days is neglected.
  Archiving always needs the administrator's explicit approval and is never triggered by inactivity.

### Functional integrity and regression assurance

Functional integrity is a first-class requirement, not a later enhancement.

- Each actively maintained repository should have, where practical: a stated core function, meaningful
  automated tests of that function, a reproducible build, CI on pull requests and on the default branch,
  and current evidence that validation passed. Expectations follow the repository's kind: a static site,
  library, API, educational example and game are validated differently.
- Prefer meaningful unit tests (behavior, rules, interfaces, errors) over counts or coverage percentages;
  for older repositories recommend characterization tests before dependency or structural changes.
- Distinguish evidence types: a build that succeeded is not proof tests ran; a skipped test job is not
  proof tests ran, even though GitHub treats it as satisfying a required check; a deployment is not proof
  the application works; an HTTP 200 is not proof the core function works.
- **Boundary:** each repository owns its tests and workflows; GitHub runs them; GitHub Stats Spark
  consumes, assesses and presents the evidence and generates repository-specific recommendations and
  DevSpark prompts. It never runs untrusted repository code in the privileged container; isolated local
  execution would be a separate capability justified by demonstrated need.

### Safe maintenance

Never recommend merging a dependency change only because Dependabot opened it, it fixes a vulnerability,
the version step is small, it is old, or a build passed. The intended workflow: identify the need →
establish the default branch's functional baseline → review the change and its risk → check regression
protection (strengthen it where needed) → apply the smallest justified change → run builds and tests →
confirm the default branch and any deployment stay healthy → record the outcome and refresh evidence.
Urgent security findings still get prompt attention: where regression protection is missing, recommend
targeted validation, a mitigation, or an explicit risk-based disposition rather than indefinite delay.
Consequential operations need current-state validation, explicit approval of the exact repository and pull
request, an audit record and post-operation verification; no arbitrary command execution and no
unattended destructive operations. **Automatic merging** of a dependency update is allowed only where the
repository's required checks include a successful build and passing unit tests; elsewhere updates wait
for a person.

### Public presentation

Publish only evidence-backed claims: never call a repository secure, reliable, functional or validated
without adequate current evidence. Never publish credentials, unpublished vulnerability detail, internal
notes, client associations, private repositories or operational logs. Every new public field is
allowlisted and tested (constitution Principle VII). A failed collection or publication never replaces the
last good public portfolio.

### Feature justification test

An active-roadmap feature must answer yes to at least one: does it improve the public repositories;
identify or resolve neglect; preserve core function during maintenance; improve security without
breaking function; give meaningful evidence of trustworthiness; improve a visitor's evaluation; or reduce
the effort of sustaining the portfolio? Otherwise defer it. Passing the test is necessary, not sufficient:
value must justify complexity.

## Current Baseline

Assessed 2026-12-06 against `main` at 31c5156 (code, tests, CI workflows, the 2026-12-06 audit, the server
deployment and GitHub). The previous external review examined 3df85a0; this baseline supersedes it.
Capability rows updated 2026-12-09 against `main` at 24f8ad1, after ps-029 and the Dependabot cleanup;
the portfolio figures below are still those of 2026-12-06.

**Portfolio, measured 2026-12-06 with `gh` (public, non-archived only):** 33 repositories plus 7 public
forks awaiting a curation decision; 16 private repositories are out of scope. 39 open pull requests across
17 repositories (37 Dependabot, 2 human), 15 older than 30 days, none older than a year. The original
catalyst was 69 open pull requests, some years old (several in repositories that are private or now
archived); a manual cleanup on 2026-12-06 merged 29 dependency updates, closed 3 stale ones and archived one
private repository. Two public repositories have failing default-branch CI that blocks their updates
(`RequestSpark`, `DataSpark`), and `AsyncSpark`'s tests have failed on `main` since July.

**Capability assessment.** "Verified" means confirmed on the server or by direct observation, not only by
a completed spec.

| Capability | State | Evidence and notes |
| --- | --- | --- |
| Three-container stack (web, api, worker), Portainer, volumes, backups and restore | Implemented, verified | ps-001, ps-002, ps-009; running at 192.168.1.197:8086; restore drill passed |
| SQLite registry, sources, discovery, de-duplicated portfolio | Implemented, verified | ps-003; `src/spark/registry/`; migrations 1–12 applied on the server (11 and 12 from ps-029, deployed 2026-12-09) |
| Admin authentication, encrypted tokens, admin UI | Implemented, verified | ps-004; Argon2id, sessions, CSRF, Fernet |
| Per-source collection, scope selector, collect now | Implemented; ps-025 hand checks open | ps-021, ps-022, ps-025 |
| Classification domains and managed lists | Implemented, verified | ps-023; seeded Tier (Core, Supporting, Archive), Type, Lifecycle (Active, Maintenance, Experiment, …), Stack |
| Dependabot alerts, lifecycle, history, time to fix | Implemented; ps-007 browser check open | ps-006, ps-007; `src/spark/security/` |
| Website availability and TLS checks | Implemented; down→incident→up check open | ps-011; `src/spark/sites/` |
| Repository homepages monitored, Check now, site↔repository navigation | Implemented, deployed 2026-12-09 (ps-029); hand checks open | `sites/homepages.py`: each stewarded repository's homepage (or Pages address) is synced after discovery; Check now on a down site; Repositories column, filter and Monitored websites section |
| Public Pages export (allowlist, check, publish after collection) | Implemented, verified | ps-024; `src/spark/pages/`; unsafe trees refused. Unverified: that a partly failed collection cannot publish a reduced portfolio |
| Repository "fix score" prompt | Implemented, generic | `FixScorePromptSection.jsx`; built from attention signals, not from maintenance findings |
| Attention score (security, PRs, dependencies, staleness) | Implemented; to be demoted | `unified_data_generator.py`, `ranker.py`; one composite number, which the four pillars replace as the lead view |
| Scope: private repositories | Implemented (ps-005, 2026-12-06) | one eligibility rule everywhere; private repositories are not stewarded or exported |
| Scope: archived repositories | Implemented (ps-005, 2026-12-06) | archived repositories are outside stewardship, including Security |
| Scope: forks | Implemented (ps-005, 2026-12-06) | forks excluded by default with the reason and included on demand |
| Protection of generated data | Implemented (ps-005, 2026-12-06) | `/data/` needs sign-in; a failed source cannot shrink the published site |
| Pull request inventory | Implemented (ps-010, 2026-12-06) | `src/spark/maintenance/`: every open and recently closed pull request with checks, Dependabot detail, required checks and human activity. Was: counts only in `fetcher.fetch_pull_request_summary` |
| Build and test evidence | Implemented (ps-010, ps-026, 2026-12-06); deployed 2026-12-09, post-deploy evidence open | Classified checks per pull request and default-branch head commit, tests run or missing, latest result and age, auto-merge gate finding (`maintenance/assurance.json`). Was: `has_ci_cd`/`has_tests` file presence only |
| Repository figure age | Implemented (2026-12-07, outside a PS) | `data_freshness.py`: oldest cached reading per repository, shown in the drawer and published as `figures_fetched_at`; a full collection now always re-reads Dependabot alerts (863895d) |
| Releases | Partial | latest release tag and date per repository (`cache_refresh_metadata.py`) |
| Functional baseline per repository (core function, validation approach) | Implemented (ps-026); none recorded yet | Admin → Repositories; registry table `functional_baseline` |
| Maintenance inbox, recorded dispositions, outcome tracking | Missing | the 2026-12-06 cleanup was done by hand with `gh` |
| Dependency update automation | Implemented outside the app, trial | `ops/repo-upkeep/`: grouped weekly Dependabot settings, auto-merge of minor and patch (and GitHub Actions majors) behind a required-CI ruleset; on trial in `github-stats-spark`, `Texecon`, `DataSpark` since 2026-12-06. In `github-stats-spark` the gate held while `main` was red and auto-merged #34 once a rebase passed (2026-12-09) |
| Curated public presentation (description, role, lifecycle, demo links, evidence) | Missing | the public landing page (summary and repository list) shows statistics and attention, not curated or evidence fields |
| Notifications | Missing | ntfy approved as the channel (ps-008) |
| Tests and CI | Implemented, green | pytest 823, vitest 284 (2026-12-09). `validate.yml` was red on `main` 2026-12-06 to 07 (an unpinned black 26 reformatted `pulls.py`), green since abbc6ca. Linters are still unpinned. Audit 2026-12-06 resolved except six justified large modules |

**No longer required for the active roadmap:** client/project/application modelling for client portfolios
(kept, used only for grouping), multi-provider presence analytics, broad delivery intelligence, signal
scoring.

**Constitution** (`.knowledge/governance/constitution.md` v1.3.0): Principle VII permits private and client
data in self-hosted mode; the refocus narrows what is collected but needs no amendment. Principle I's
800-line rule applies to six large modules (fetcher, visualizer, unified data generator, summarizer,
calculator, CLI handlers) before their next feature change. ps-010 and ps-026 avoided them by building in
the new `src/spark/maintenance/` package (largest module 492 lines); ps-020 and ps-028 are likely to touch
the generator and must split or justify it first.

## Themes

Ordered by the active sequence. Everything here passes the feature justification test.

1. **Stewardship boundary** (trusted foundation): delivered, see
   [ps-005](specs/complete/ps-005-private-data-boundary.md).
2. **Maintenance and functional evidence** (know what needs work and whether it is safe to change):
   [ps-010 Pull request and CI evidence](specs/complete/ps-010-github-delivery-evidence.md) (delivered),
   [ps-026 Functional assurance evidence](specs/complete/ps-026-functional-assurance-evidence.md)
   (delivered; deployed 2026-12-09)
3. **Resolve neglected maintenance:**
   [ps-027 Maintenance inbox and pull request disposition](specs/ps-027-maintenance-inbox-and-pr-disposition.md)
4. **Intentional lifecycle and trust:**
   [ps-020 Repository lifecycle, curation and maintenance policy](specs/ps-020-portfolio-classification-and-signal-scoring.md)
5. **Curated public portfolio:**
   [ps-028 Curated public portfolio showcase](specs/ps-028-curated-public-portfolio.md)
6. **Sustain:**
   [ps-008 Stewardship notifications](specs/ps-008-critical-alert-notifications.md)

**Deferred opportunity backlog** (kept, not in the active sequence; each carries a deferral blocker and
returns only when a demonstrated stewardship need justifies it):
[ps-012 Lighthouse audits](specs/ps-012-lighthouse-audits.md),
[ps-013 DevSpark roadmap visibility](specs/ps-013-devspark-roadmap-visibility.md),
[ps-014 Synthetic smoke checks](specs/ps-014-synthetic-smoke-checks.md),
[ps-015 Release timeline and verification](specs/ps-015-release-timeline-and-verification.md),
[ps-016 Search visibility](specs/ps-016-search-visibility.md),
[ps-017 Traffic and field performance](specs/ps-017-traffic-and-field-performance.md),
[ps-018 Client and executive reports](specs/ps-018-client-and-executive-reports.md),
[ps-019 Optional AI-assisted narrative](specs/ps-019-ai-assisted-narrative.md).
Also deferred without a PS: private-repository and client portfolio management, multi-tenant
administration, enterprise observability, Google Analytics/Search Console/Clarity, comprehensive
Lighthouse monitoring, general-purpose synthetic monitoring, BoldOps rebranding, workflow automation,
universal test execution, direct execution of maintenance operations from the UI, alert-history
retention, Trivy/SBOM/Scorecard, and the archived signal classifier (`archive/004-portfolio-intelligence`).

### Specification disposition

| Item | Disposition | Direction |
| --- | --- | --- |
| ps-005 Private and client data boundary | **Refocus** | Enforce public, non-archived eligibility everywhere; protect generated data and admin operations; keep the last good publication. Private and client data storage dropped from scope |
| ps-010 GitHub delivery evidence | **Refocus** | Per-pull-request inventory with checks and dependency detail, default-branch CI results, latest release. Deployment records and Dependabot-to-alert matching dropped |
| ps-020 Portfolio classification and signal scoring | **Refocus** | Portfolio role and lifecycle classification on the existing domains, per-lifecycle maintenance policy, explainable per-pillar indicators. Signal scoring and the archived classifier retired |
| ps-008 Notifications | **Refocus** | Actionable stewardship findings (urgent pushes and a weekly digest) instead of alert-only notices |
| ps-026 Functional assurance evidence | **New** (gap) | Test-execution evidence, functional baselines, validation states |
| ps-027 Maintenance inbox and PR disposition | **New** (gap) | Prioritized findings, recorded dispositions, generated commands and DevSpark prompts, outcome refresh |
| ps-028 Curated public portfolio showcase | **New** (gap) | The existing landing page and repository list enriched with curated descriptions, role, lifecycle, links and evidence-backed indicators |
| ps-012 Lighthouse audits | **Defer** | Lightweight link and presentation checks move to ps-028 |
| ps-013 DevSpark roadmap visibility | **Defer** | Repository maintenance prompts move to ps-027 |
| ps-014 Synthetic smoke checks | **Defer** | Repository-owned smoke evidence is consumed by ps-026 |
| ps-015 Release timeline and verification | **Defer** | Latest relevant release moves to ps-010 and ps-028 |
| ps-016, ps-017, ps-018, ps-019 | **Defer** | Outside public stewardship |
| ps-029 Repository homepage monitoring and site navigation | **New, delivered** 2026-12-09 | Removes the manual step from ps-011 for repository websites; ps-028 reuses its homepage environments for demonstration links |
| Completed ps-001–004, 006, 007, 009, 011, 021–025 | **Retain** | Delivered capability stays; the attention score is demoted below the pillars, not removed |

No item is retired outright; retired parts are recorded inside the refocused items.

### Sequence and dependencies

```text
ps-004 → ps-005 → ps-010 ─┬→ ps-026 ─┐
                           └→ ps-027 ─┼→ ps-028   (ps-028 also needs ps-020, ps-024)
ps-005, ps-023 → ps-020 ──────────────┘
ps-027 → ps-008
```

Recommended order: **ps-005, ps-010, ps-026, ps-027, ps-020, ps-028**, then ps-008. ps-020 can move earlier
at any point (it needs only ps-005 and ps-023), and ps-027 can start once ps-010 lands, gaining functional
findings when ps-026 follows. Each item is independently useful.

### Milestone: Portfolio Stewardship Ready

Reached when ps-005, ps-010, ps-026, ps-027, ps-020 and ps-028 are delivered and deployed, and the
administrator can: open the workbench and see the portfolio's condition; find the most important work;
judge each repository's regression protection; review outstanding pull requests and dependency updates;
start justified maintenance; confirm core function survived it; record dispositions; curate role
and lifecycle; and publish a trustworthy portfolio. Broader capabilities are reconsidered only after this
milestone, driven by friction found while maintaining the portfolio, including this repository.

### Success measures

Measured over eligible repositories only; private and archived repositories never count. Missing data is
never counted as success, and a falling pull request or alert count never hides broken function.

| Measure | Baseline 2026-12-06 | Target |
| --- | --- | --- |
| Eligible repositories inventoried | 33 + 7 forks to decide; app inventory includes private | 100%, eligible only |
| Eligible repositories with role and lifecycle set | Not measured (Tier/Lifecycle partly assigned) | 100% |
| Neglected pull requests (not evaluated or updated for over 14 days) | 1 by last update; 15 open more than 30 days with no recorded evaluation (rebases on 2026-12-06 count as updates) | 0 |
| Critical/high alerts without disposition | Not measured on eligible scope | 0 |
| Core default-branch build failures without explanation | Cores not yet chosen | 0 |
| Cores with documented core function and meaningful regression tests | 0 documented | All |
| Automatic merges gated on a build and passing unit tests | Trial on 3 repositories; all three run unit tests and a build in their required checks | All automatic merges |
| Broken core demo or documentation links | Demonstration homepages monitored automatically since ps-029 (deployed 2026-12-09); documentation links not measured | 0 |
| Public portfolio freshness | Published after each 6-hourly collection | Normally within 24 h |
| Routine maintenance effort | Hours (manual cleanup 2026-12-06) | About 30 min a week |
| Additional recurring hosting cost | $0 | $0 |
| Confidential data published | 0 (allowlist test) | 0 |

## Decisions

**2026-12-06, developer brief (Public Portfolio Stewardship):** the product refocuses on stewardship of
public repositories (Curate, Maintain, Validate, Showcase). BoldOps as a direction and name is set aside;
GitHub Stats Spark stays the product and repository. Active scope is public, non-archived repositories of
`markhazleton` and `MakeBoldSolutions`. Incomplete items are dispositioned as in the table above. The three
containers, SQLite, the allowlisted Pages export and the Python collectors are retained.

**Approved earlier and still in force:**

- **SQLite is the persistent store**; JSON is the export layer for the CLI and Pages.
- **Administrator credentials in SQLite** as a slow salted hash; third-party secrets encrypted with a key
  held outside the database.
- **Self-hosted mode** (constitution v1.2.0 Principle VII) and **server-published Pages** (v1.3.0): every
  enabled source is public with no opt-out; alert counts are never published.
- **Website checks** (ps-011 defaults): home-server probes every 5 minutes behind an SSRF guard; site data
  stays on the server.
- **ntfy is the notification channel** (ps-008).
- **GitHub authentication:** fine-grained PAT connections first, schema ready for a GitHub App.
- **Alert-history retention deferred** (2026-12-05): nothing is pruned.

**2026-12-06, developer decisions on the refocus:**

- **Auto-merge gate:** automatic merging requires a successful build and passing unit tests in the
  repository's required checks. Basis: dependency updates must not break function. The three trial
  repositories meet it (`npm run test:run`, `dotnet test`, pytest and vitest in `run-validation.ps1`); the
  other auto-merge drafts in `ops/repo-upkeep` must be confirmed before rollout, and ps-026 provides the
  evidence from then on.
- **Forks:** lower priority; excluded by default, included on demand.
- **Classification names** describe a managed portfolio of products and its management state, not
  marketing value: portfolio role Core, Supporting, Reference, Experiment on the existing Tier domain
  (Archive leaves Tier; it is a lifecycle state); lifecycle Active, Stable, Limited Support, Retirement
  Candidate, Archived on the existing Lifecycle domain (Maintenance → Stable). Existing values are renamed
  or added, not duplicated.
- **Neglect:** a pull request not evaluated or updated for more than 14 days is neglected, in every
  repository. Evaluation means a recorded disposition (ps-027); until then the last update is the measure.
- **Public landing page stays** as it is: a portfolio summary with the list of repositories. ps-028 enriches
  it rather than replacing it.

- **Public attention score replaced:** the public repository list drops the attention score in favour of
  the per-pillar evidence indicators (ps-028); the score remains an internal ranking in the workbench.

## Delivered

All on `main` and running on the home server (stack `github-stats-spark`, Portainer).

| Item | Result |
| --- | --- |
| [ps-001 Docker foundation](specs/complete/ps-001-docker-foundation.md) | Dashboard served from Docker/Compose on port 8086 |
| [ps-002 Scheduled collection and status](specs/complete/ps-002-scheduled-collection-and-status.md) | Worker collects every 6 hours; status banner shows freshness |
| [ps-003 Source registry and portfolio](specs/complete/ps-003-source-registry-and-portfolio-collection.md) | SQLite registry, discovery, de-duplicated `portfolio.json` |
| [ps-004 Admin API and management UI](specs/complete/ps-004-admin-api-and-source-management-ui.md) | Sign-in, add/edit/disable sources, GitHub tokens, refresh now |
| [ps-009 Operational hardening and backup](specs/complete/ps-009-operational-hardening.md) | Verified backups, restore, limits; rollback drill passed |
| [ps-021 Organization and repository dashboards](specs/complete/ps-021-source-dashboards-and-switching.md) | Each enabled user, org, and repo source has a dashboard and appears in the header switcher |
| [ps-006 Dependabot dashboard and lifecycle](specs/complete/ps-006-dependabot-security-dashboard.md) | Security view of every alert with coverage reasons, filters, CSV export and stored history |
| [ps-023 Classification domains and managed lists](specs/complete/ps-023-classification-domains.md) | Managed lists and administrator-defined domains; bulk classify; classifications in `portfolio.json` |
| [ps-022 Unified operator experience](specs/complete/ps-022-unified-operator-experience.md) | One scope selector every section follows; shared components; one alert count |
| [ps-024 Public multi-source GitHub Pages](specs/complete/ps-024-public-multi-source-pages.md) | All enabled sources on github-stats.makeboldspark.com, published by the worker after each collection |
| [ps-011 Website registry and availability](specs/complete/ps-011-website-availability-monitoring.md) | Registered environment URLs checked every 5 minutes behind an SSRF guard; Sites section (deployed 2026-12-05) |
| [ps-025 Per-source collect now](specs/complete/ps-025-per-source-collect-now.md) | Collect now per source and for everything; concurrent requests refused (deployed 2026-12-05) |
| [ps-007 Alert history and remediation metrics](specs/complete/ps-007-alert-history-and-trends.md) | Security → History: new and resolved, time to fix, recurrence, aging, 12-month trend (deployed 2026-12-06) |
| [ps-005 Stewardship boundary and protected workbench data](specs/complete/ps-005-private-data-boundary.md) | One eligibility rule (public, non-archived, forks on demand) everywhere; generated data behind sign-in (deployed 2026-12-06) |
| [ps-010 Pull request and CI evidence](specs/complete/ps-010-github-delivery-evidence.md) | Every open and recently closed pull request with checks, Dependabot detail and human activity; default-branch workflow results; Maintenance section (deployed 2026-12-06) |
| [ps-026 Functional assurance evidence](specs/complete/ps-026-functional-assurance-evidence.md) | Classified checks, tests on pull requests and the default branch with age and staleness, per-repository baselines, auto-merge gate findings in Maintenance (merged 2026-12-06; deployed 2026-12-09) |
| [ps-029 Repository homepage monitoring and site navigation](specs/complete/ps-029-repository-homepage-monitoring.md) | Each stewarded repository's homepage or Pages address monitored automatically, Check now on a down site, navigation between a site and its repositories (PRs #38 and #39; deployed 2026-12-09) |

Open checks on delivered work: ps-011 down→incident→up with a stoppable test site and refusal of localhost
and internal addresses; ps-025 scoped collect and a refused second click; ps-007 History panel in the
browser and reopen times after a security refresh; ps-005 a signed-in browser session and `docker/smoke.sh`
with administrator credentials; ps-010 a merged pull request leaving the open list; ps-026 post-deploy
evidence (gate findings match GitHub's rulesets; secret-scan-only repositories show tests missing); ps-021 a single-repository source on the server; ps-022
a client and domain filter giving the same counts in Security and Health; independent confirmation of the
low-severity review fixes in ps-011, ps-022 and ps-023; ps-029's `Homepage sites` log and any skipped
repositories, no duplicate of a hand-registered domain, Check now closing an incident (it also serves
ps-011's down→incident→up check), and the homepage marker in Admin → Sites.

## Where we are and what is next

**Current state (2026-12-09).** The stack collects every enabled source, shows security history and site
availability, and publishes the public site. Redeployed 2026-12-09 from `main`, so the server now runs
ps-026, ps-029 (repository homepages monitored automatically, Check now, navigation between sites and
repositories) and the 2026-12-07 figure-age and alert-refresh changes. Repository homepages appear as
monitored sites, and the twelve hand-registered domains are in place. Dependency upkeep for public repositories is now partly
automated outside the app (`ops/repo-upkeep`, trial in three repositories). The app now knows which
repositories it stewards, every open pull request with its checks, and whether each repository's tests
actually run, but not what has been decided about any of it, so stewardship still needs manual judgement
and `gh`.

**Delivered: ps-005 (2026-12-06).** 38 of 45 repositories are stewarded (7 forks excluded until
included); generated data needs sign-in; a failed source cannot shrink the published site.

**Delivered: ps-010 (2026-12-06).** All 38 stewarded repositories read; 25 open pull requests (20 Dependabot,
9 failing checks, 1 conflict) in the Maintenance section, matching GitHub.

**Delivered: ps-026 (merged 2026-12-06; deployed 2026-12-09).** Before merge, a live read showed
KeyPressCounter with tests missing (GitGuardian only), DataSpark failing `build-test` on main, and Texecon's
required check building without testing. A review on 2026-12-07 fixed skipped test jobs reading as passed.

**Delivered: ps-029 (merged and deployed 2026-12-09).** A stewarded repository's homepage, or its Pages
address, becomes a monitored site with an application created when missing; sites and repositories link
both ways. After the redeploy, homepage sites appeared on the server.

**Before the next item:** collect the post-deploy evidence for ps-026 and ps-029 (see open checks above),
declare `validate: build, test` for github-stats-spark, and record baselines for the repositories you mean
to make Core.

**Smallest useful next increment: ps-027.** ps-010 and ps-026 now say what needs work and whether it is
safe to change; ps-027 turns that into a prioritized inbox with recorded dispositions, which also gives
the 14-day neglect rule its "evaluated" measure. ps-020 remains unblocked and can run alongside; choosing
Core repositories early sharpens ps-027's priorities. Start with `/devspark-specify ps-027`.

**Housekeeping, not roadmap items:**
- Fix `DataSpark`'s default-branch build (two NuGet advisories fail restore) and `RequestSpark` CI.
- Pin linters to a major version in `requirements-dev.txt`. `black>=23.7.0` is still unpinned; an unpinned
  black 26 release turned CI red without a code change.
- Renew the expired NuGet key used by `Slurper`.
- Change the admin password and remove it from the stack environment.
- Rotate the Portainer token file and replace the stale `~/github.token`.
- Set up an off-host backup copy.
- Check the auto-merge trial in `Texecon` and `DataSpark`.

Done 2026-12-09: the `github-stats-spark` Dependabot backlog is cleared.
- #22 (python-dateutil 4), #35, #36 and #37 were merged; #34 was auto-merged by the gate after its rebase.
- #33 (Node 25, not long-term support) was closed and its major version ignored.
- #32 (npm majors) was replaced by #40 after Dependabot did not rebase it.
- Merged branches were deleted.
