# VM reports into the private Sites inventory

Implement an owner-exported, allowlisted VM JSON report accepted by the existing
authenticated preview/import UI. Keep schema 1 compatibility and curated decisions.

- Schema 2 carries stable server identity and observation timestamp, existing IIS
  facts/repository relationships, reported assembly/version/commit evidence, and
  bounded transition-run observations including restore-waiver outcome.
- Preserve prior property keys through an explicit VM mapping/baseline; refuse
  cross-server key collisions. A directory change never identifies a new property.
- Keep run observations in private registry history; deduplicate repeated states,
  reject stale inventory, retain older DNS observations when the VM did not collect DNS.
- Render deployment facts and run history beside repository links/monitoring.
  Reported commits are distinguished from verified provenance and public health.
- A PowerShell exporter handles live IIS or existing owner-produced inventory,
  gathers only selected metadata, and never includes secrets, databases, raw logs,
  key material or private waiver reasons. Integrate into the VM toolkit menu.
- Verify PowerShell/Python interoperability with real generated fixture JSON,
  idempotence, curation/history preservation, malformed/stale/conflicting inputs,
  admin/CSRF controls and exclusion from public exports. Build a new toolkit ZIP.

Deploying the updated running Stats Spark stack, collecting the first live VM
report and importing into that running stack remain owner-operated handoff steps.

Completed locally: schema-2 exporter/menu and private import/history UI, stable-ID
collision/staleness guards, curation and DNS preservation, and a verified .3 toolkit.
Validated with both PowerShell runtimes, 63 Python tests, 29 frontend tests,
frontend lint/format/build, and real PowerShell-to-Python fixture imports. The
archived owner inventory upgraded 16 properties/25 hosts with 0 new keys and
retained decisions. Separate private sidecar config preserves all 16 old keys;
7 source mappings are confirmed and 9 need review. No live infrastructure changed.
