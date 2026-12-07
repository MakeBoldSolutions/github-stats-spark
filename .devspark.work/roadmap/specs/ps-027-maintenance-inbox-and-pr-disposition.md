---
id: ps-027
title: Maintenance inbox and pull request disposition
status: proposed
order: 230
depends_on: [ps-010]
blockers: []
delivery: []
---

# ps-027: Maintenance inbox and pull request disposition

## Outcome

The workbench answers "what can I do in the next 30 minutes that most improves my public portfolio?" with a
prioritized inbox of findings, each with its evidence, the recommended action, links, ready-to-run `gh`
commands and a repository-specific DevSpark maintenance prompt. Every outstanding pull request can be given
an intentional disposition that is recorded, reviewed when due, and checked against GitHub after the action.

## Current Reality

No inbox, dispositions or outcome records exist; the 2026-12-06 cleanup of 69 pull requests was done by hand
with `gh`, with decisions kept only in conversation. The repository drawer has a generic "fix score" prompt
(`FixScorePromptSection.jsx`, about 590 lines) built from attention signals. Security alerts, site checks,
pull requests with their checks and Dependabot detail (ps-010, `maintenance/pull_requests.json`) and
functional assurance with auto-merge gate findings and per-repository baselines (ps-026,
`maintenance/assurance.json`) are stored in `src/spark/maintenance/` and the registry, but none is turned
into findings, and no decision about them is recorded.

## Scope and Independence

In scope: findings from stored evidence for eligible repositories (aging or neglected pull requests,
possible supersession when GitHub or Dependabot says so, failing default-branch CI, open critical and high
alerts, broken registered links, failed publication, and test-protection gaps once ps-026 exists), each with
repository, evidence, observation time, policy breached, priority, recommended action, links and
validation needed; pull request dispositions (merge after validation, update or rebase, consolidate,
close as superseded, close as obsolete, defer with reason and review date, investigate, strengthen tests
first); dispositions and outcomes recorded with time and who decided; after the administrator acts in
GitHub, the next collection confirms the outcome and closes or reopens the finding; generated `gh` commands
for the chosen disposition; a stewardship prompt per repository that evolves the existing fix prompt and
instructs a coding agent to establish the functional baseline, strengthen tests where needed, resolve the
listed updates in small validated steps, never weaken tests, and record what was validated.

Out of scope: executing commands from the UI (deferred until its value is demonstrated; when added it needs
current-state checks, explicit approval of the exact repository and pull request, an audit record and
post-action verification); notifications (ps-008); public display.
Standalone: works with ps-010 evidence alone and gains functional findings when ps-026 lands.

## Future Health

Findings are derived from stored evidence and policy, so ps-008 and ps-028 reuse them. Split or justify
`FixScorePromptSection.jsx` (over 500 lines) rather than grow it. Commands are generated text, never run.

## Dependencies and Decisions

Prerequisite: ps-010. Neglect (decided 2026-12-06): a pull request not evaluated or updated for more than
14 days; a recorded disposition counts as evaluation and resets the clock until its review date. Open: priority order (recommend security with known exploitation, Core failures,
neglected pull requests, test gaps, documentation); whether a deferred disposition hides the finding until
its review date (recommend yes, with a "deferred" count).

## Completion Expectations

Every open pull request in an eligible repository appears in the inbox or carries a disposition; a deferred
pull request returns on its review date; a disposition and its outcome survive restarts and backups; a
merged or closed pull request clears its finding at the next collection, and one that reappears reopens it;
generated commands name the exact repository and pull request; the prompt lists the repository's actual
findings; tests cover finding rules, disposition lifecycle and outcome reconciliation.
