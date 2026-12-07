---
title: Dependabot alert storage, export and history
type: architecture
appliesTo:
  - src/spark/security/
  - src/spark/worker/security.py
  - frontend/src/components/Security/
  - frontend/src/utils/alertHistory.js
  - frontend/src/utils/dependabot.js
---

# Dependabot alert storage, export and history

## Refresh

After every full collection (scheduled, on start or "Collect all now"), and between collections on its
own interval (`SPARK_SECURITY_INTERVAL`, default 6 h; `off` disables it), the worker reads every Dependabot alert, in every state, for each public repository an enabled source reaches
(`src/spark/worker/security.py`). A source's "Collect now" refreshes only that source's repositories.
The refresh stops early when the GitHub rate limit runs low and resumes next time.

## Storage

Alerts are upserted by repository and number into `dependabot_alert` and never deleted; a failed or
partial read changes no alert. A row holds only the alert's current state, so every change of state a
successful read sees is also logged in `dependabot_alert_transition` (a first sighting is not a change).
`dependabot_coverage` records what the last check of each repository found, including why it could not
be read, so an unreadable repository is never shown as having zero alerts. Each successful read also
adds a counts observation.

## Export

`src/spark/security/export.py` writes `security/dependabot.json` for the Security view: public
repositories reached by an enabled source, their coverage and counts, and every alert with its age and
the times it was seen to reopen. Alerts of repositories no enabled source reaches are only counted
(`untracked`), without names, and are not treated as resolved. The file is served on the LAN and is
never part of the public Pages export.

## History

The Security view computes history in the browser (`frontend/src/utils/alertHistory.js`) for the scope
selected, as of the file's generation time: alerts new and resolved in the last 30 days, time to fix
(median and 90th percentile, fixed alerts only), recurring alerts (reopened, or the same advisory,
package and manifest again after an earlier alert closed), open alerts by age, and alerts opened,
resolved and open per month for 12 months. It uses GitHub's own created, fixed and dismissed dates, so it
reaches back before the stack existed. Stored history is kept in full; nothing is pruned.
