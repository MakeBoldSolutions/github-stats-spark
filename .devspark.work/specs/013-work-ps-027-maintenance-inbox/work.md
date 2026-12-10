# Work: ps-027 Maintenance inbox and pull request disposition (first increment)

**Status**: Complete

## Intended outcome

The workbench answers "what can I do in the next 30 minutes that most improves my public portfolio?" with
a prioritized inbox of findings drawn from evidence the server already stores. Each finding shows its
evidence, when that evidence was observed, the policy it breaches, its priority, the recommended action,
links, and ready-to-copy `gh` commands. Every open pull request in a stewarded repository can be given a
recorded disposition. After the administrator acts in GitHub, the next collection confirms the outcome:
it closes the finding, or reopens it when the issue comes back.

## Acceptance evidence

- **pytest, finding rules.** Each rule derives findings from stored evidence for stewarded repositories
  only:
  - an open critical or high Dependabot alert;
  - failing default-branch CI or tests (ps-010, ps-026);
  - a neglected pull request: not updated, and not given a disposition, for more than 14 days;
  - a test-protection gap (ps-026: tests missing or stale, or an auto-merge gate finding);
  - a down monitored site (ps-011, ps-029) or a failed Pages publication (worker status);
  - an aging pull request, a merge conflict, or supersession that GitHub or Dependabot reports.
- **pytest, priority.** Findings are ordered in levels: security, then failing CI or tests (Core
  repositories first), then neglected pull requests, then test gaps, then sites and publication, then
  the rest. Within a level the oldest comes first. Core means the Tier classification `core` (ps-023)
  where one is set.
- **pytest, finding identity.** A finding has a stable key (repository, kind, subject such as the pull
  request number or alert number), so it keeps the same key across collections and its disposition
  stays attached to it.
- **pytest, disposition lifecycle.** The dispositions are:
  - merge after validation;
  - update or rebase;
  - consolidate;
  - close as superseded;
  - close as obsolete;
  - defer, with a reason and a review date;
  - investigate;
  - strengthen tests first.

  Each is recorded with its time and the administrator who decided. A disposition counts as evaluation
  for the 14-day neglect rule until its review date. A deferred finding stays visible, dimmed and sorted
  to the bottom, and becomes active again on its review date.
- **pytest, outcome reconciliation.** When a pull request is merged or closed, or an alert is fixed or
  dismissed, its finding is resolved at the next collection, and the outcome is recorded against the
  disposition. A finding whose cause returns reopens with its history.
- **pytest, commands.** The generated `gh` commands name the exact repository and pull request for the
  chosen disposition. They are text only and are never executed.
- **Registry.** Dispositions and outcomes are kept in the registry (a new migration), so they survive
  restarts and backups. Writes need the admin session and CSRF, like other admin writes.
- **vitest.** An Inbox in the Maintenance section lists findings in priority order with their evidence,
  recommendation, links and commands. The administrator can record a disposition from the inbox.
  Deferred findings are dimmed. The inbox follows the scope selector.
- **Local-only.** The inbox and dispositions stay under `/data/` (signed in) and are never added to the
  Pages export (constitution VII).

## Material exclusions

- The repository-specific DevSpark stewardship prompt, which evolves `FixScorePromptSection.jsx` (597
  lines, to be split first). It is a later increment; the PS should be right-sized with
  `/devspark-roadmap`.
- Executing commands from the UI.
- Notifications (ps-008).
- Any public display.

## Operating assumptions

- One trusted administrator. "Who decided" is the signed-in admin user.
- Findings are rebuilt after each collection and after the existing Dependabot and pull request
  refreshes.
- Self-hosted server only. Pages builds see no inbox.

## Material decisions (developer, 2026-12-09)

- **Scope:** the inbox first; the stewardship prompt is a separate later increment.
- **Priority:** security first, in the order listed under Acceptance evidence.
- **Deferred findings:** stay visible, dimmed and sorted to the bottom, rather than hidden. A deferral
  still counts as evaluation for the neglect rule (roadmap decision of 2026-12-06).

## Invariants

- **Domain invariant:** a finding's identity (repository, kind, subject) is stable across collections,
  and a disposition stays bound to it. A finding is resolved only by evidence from GitHub, never by
  recording a disposition.
- **Architectural constraint:** findings derive only from stored evidence and policy. No new GitHub
  reads are added to build them, so ps-008 and ps-028 can reuse them.

## Verification

- **Verify shape:** a datastore change (a new migration), so apply it to a populated copy of the current
  database before merging.
- **Post-deploy** (`stage: post-deploy`, `evidence_class: deployed`): take a registry backup first. Check
  that the inbox's open pull requests match GitHub, and that a pull request merged in GitHub clears its
  finding at the next collection.

## Implementation (2026-12-09)

- Rules: `src/spark/maintenance/findings.py` (`derive_findings`, `pull_request_commands`). Inbox:
  `src/spark/maintenance/inbox.py` (`reconcile`, `record_disposition`, `build_inbox`). Registry migration
  13 adds `finding` and `finding_disposition`.
- API: `GET /api/inbox`, `POST /api/dispositions` (`src/spark/api/inbox_routes.py`), with an admin session
  and CSRF for writes. The worker reconciles about once a minute (`reconcile_inbox` in `loop.py`), reading
  only the registry and the last publication status.
- UI: `InboxView` at the top of Maintenance, shown only where the admin API exists, filtered to the
  repositories in scope.
- Evidence: `tests/unit/test_inbox.py` (20 tests) and `frontend/tests/Inbox.test.jsx` (6 tests). Full
  suites: pytest 842+ passed, vitest 290 passed; ruff clean; the build succeeds.
- Still to do: apply migration 13 to a populated copy of the server database (it only creates tables),
  then the post-deploy check above.

## Next useful action

`/devspark-create-pr`.
