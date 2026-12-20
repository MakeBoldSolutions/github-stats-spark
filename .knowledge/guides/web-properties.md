# Manage web properties in the self-hosted dashboard

The **Sites** section connects a property's GitHub repository, public addresses, IIS configuration, Cloudflare DNS observations, lifecycle and next action. The existing availability tables remain below the inventory. All imported properties are visible in the inventory, with their own search and lifecycle filter; the availability section follows the dashboard's portfolio scope.

Open **Availability filters** in the header to change the monitoring scope. These controls are collapsed in Sites so the property inventory stays visible on a phone.

This feature is for the signed-in, self-hosted Docker dashboard. Infrastructure records and private repository references stay in its registry database. The public Pages export contains neither these records nor the source snapshot.

## Import your reviewed inventory

1. Update the Docker deployment to the revision containing this feature. Rebuild/redeploy `web`, `api` and `worker` with the existing persistent volumes and existing secret configuration. The normal source checkout should be on the accepted branch/commit before rebuilding. For a Compose checkout, run `docker compose up -d --build`. Keep any existing secrets override/options used by that installation.
2. Sign in and open **Sites → Import IIS and Cloudflare inventory**.
3. Choose the private, reviewed inventory JSON file and select **Preview inventory**. Review new/updated/unchanged records and candidate repository mappings.
4. Confirm that the snapshot and its repository references belong in your signed-in private inventory, then import.
5. Open a property to confirm its repository, give it a friendly name, set its lifecycle/replacement URL and record its next action. Link an existing managed application, or explicitly create one for that property.
6. Review a public URL and choose **Start monitoring this URL** when wanted. This uses the existing guarded environment registration and scheduled worker. An import alone creates no monitors or managed applications.

Reimporting the same snapshot creates no duplicate records. Newer snapshots refresh observed facts and retain your curated name, application link, repository choice, lifecycle, replacement URL and next action. Older snapshots are refused. Properties absent from a later snapshot remain available for review; absence does not retire them.

Treat the registry migration like other releases: the existing database layer retains a pre-migration backup. Preserve database backups and the separate encryption key when updating the containers. This feature requires no new cloud credentials and does not connect to the IIS host.

## Reading the inventory

- **Observed configuration:** IIS site/pool/directory/bindings, exported IIS state, DNS record target/proxy settings and snapshot dates.
- **Repository relationship:** confirmed choice or unresolved candidate/ambiguous/unknown mappings. Shared physical directories remain separate IIS records. A repository relationship does not establish a deployed commit.
- **Runtime evidence:** source target and independently observed public runtime are separate fields. IIS pool CLR labels are not runtime evidence for ASP.NET Core.
- **Live availability:** existing environment checks matched by public hostname. Started in an IIS export never means that a current public health check passed.
- **Lifecycle:** your current management decision. Imported consolidation state remains visible separately so a refresh cannot silently undo your decision.

Private repository names can be associated with a private property without changing public-only GitHub discovery or publishing them in the public portfolio. The inventory does not collect private repository activity.

## Plan updates and retirement

Match each IIS binding's complete hostname to a Cloudflare DNS record, then follow its configured CNAME chain to the intended origin. Keep hostless bindings separate. A shared origin address does not identify an application: the request's Host header, edge redirects and other routing still matter. Record configuration matches separately from current public/origin responses and representative application checks.

Maintain the original source relationship and the maintained successor separately when consolidating a site. Repository metadata or homepage links do not verify the deployed commit. Record the accepted source commit, release artifact and deployed identity with the deployment evidence. Treat an inaccessible repository as unavailable rather than assuming it was deleted. Refresh GitHub evidence before using attention, dependency or security signals to prioritize maintenance.

For each property, record a reviewed purpose, owner, lifecycle decision, canonical URL/aliases and next action. Link the maintained repository's task in the next action when work is required. The current importer persists only its allowlisted fields: richer worklists, review dates and deployment manifests need their own private records or source-repository tasks. Additional JSON fields are discarded.

Use the existing lifecycle choices to track a consolidation: `review`, `redirect-pending`, `redirect-live-origin-retirement-pending`, `archive-ready` and `retired`, as applicable. Accept replacement features/data and important routes/clients before redirecting; accept the cutover before stopping an origin. Preserve recovery material and retain required redirect DNS. Repository archival and monitor retirement are separate decisions: an archived source can still have a running deployment, and a retired origin can still need a public redirect monitor.

Review maintenance weekly, reconcile IIS/DNS after deployment or binding changes and at least monthly, and review each site's continued purpose quarterly. Stable sites need security/compatibility attention even when they need no feature commits. Inactivity alone is not a retirement reason. Reuse the existing [repository upkeep configuration](../../ops/repo-upkeep/README.md), and verify that accepted source updates reach the deployed application.

Cloudflare-managed DNS does not establish Cloudflare Pages hosting. Track Pages project identity, source/branch, build configuration, custom domains and production deployment separately when that inventory is available. The importer requires real IIS fields; do not fabricate IIS sites for Pages projects. Preserve existing property keys across imports so a refresh updates records rather than duplicating them. Properties missing from a later export remain available for review and require an explicit lifecycle decision.

## Snapshot contract

Upload a JSON document under 1 MB with `schema_version: 1` (reviewed inventory) or `2` (VM report), an ISO `observed_on` date, `visibility: "self-hosted-authenticated-admin-only"`, a `repositories` visibility roster and an `iis_sites` list. This is the reviewed handoff contract implemented in `src/spark/infrastructure/models.py`.

Each site has a stable, server-scoped `inventory_key`, typed `iis` fields, a `hostnames` list with optional Cloudflare records, a `repository_relationship`, `consolidation` and optional `runtime` evidence. Namespace keys by server so two hosts' IIS site IDs cannot collide. Unrecognized input fields are discarded; they are not persisted as arbitrary metadata. DNS target and repository roster data are reduced to the fields needed for property relationships.

Dates and confidence describe the evidence available to the importer. Preview/import performs no network discovery, DNS writes, IIS changes, repository transfers/archives or automatic reassignment of uncertain mappings. Monitoring registration remains an explicit administrator action.

Refresh currently means importing another reviewed snapshot. Scheduled Cloudflare collection and direct ingestion of raw IIS ZIP files are future extensions; the current importer accepts the normalized JSON handoff. Continue using owner-produced IIS exports so no VM account access is required.

## VM report workflow

The DemoSite transition toolkit includes `Export-IISStatsSparkReport.ps1` and menu **S**. Configure its private `stats-spark-mapping.json` with an enduring server key and reviewed repository mappings; use the existing normalized inventory as its baseline to preserve previously imported keys and DNS evidence. The generic mapping example contains no owner inventory. Use **M** to edit the mapping. Run the export on the VM before/after moves and after deployments or binding changes, transfer only its JSON through a private channel, then use the same Sites preview/import workflow. No dashboard token, Cloudflare token or new VM account is needed.

Schema 2 additionally requires `server: {key, computer_name}` and a timezone-aware `observed_at` timestamp agreeing with `observed_on`. Each site can contain `deployment` (entry assembly, product version, target framework, reported commit SHA, assembly SHA-256 and evidence label), plus up to 20 allowlisted `transition_runs`. Runs carry plan ID, status/step, start/completion, previous/release paths and the truthful restore-test outcome. Private waiver reasons, key material, configuration contents, database data and raw logs are excluded. Reported assembly commits do not establish verified source provenance. Root IIS sites with no named bindings remain visible with an empty hostnames list; child applications are outside this report.

Each site's server identity is bound when its first VM report is imported. Later conflicting servers, changed keys for the same VM/IIS identity and older timestamps (including within a day) are refused. Keep the mapping and baseline when upgrading tools. Existing curated repository choices and lifecycle decisions always win over incoming observations; an improved mapping for an existing unresolved property must still be confirmed in its editor. Exact-host DNS observations retain their original dates when a VM report has no DNS collection or supplies older DNS evidence. A VM report does not refresh Cloudflare Pages evidence.

Open property details for deployed assembly/version/target/fingerprint and recent transition outcomes. Distinct imported run states are retained in private history; repeated states are deduplicated. Export after each accepted move or rollback because VM journals hold the latest state. The UI shows the latest 20 retained observations; subsequent imports without journals do not erase history. This is an operator report, not live health or a durable event stream. Retiring a site remains an explicit lifecycle decision.

## API and storage

- `GET /api/infrastructure`: properties, monitoring associations, counts and recent imports.
- `POST /api/infrastructure/preview`: validate an `inventory` and return its proposed changes.
- `POST /api/infrastructure/imports`: apply the inventory with explicit `private_inventory: true`.
- `PATCH /api/infrastructure/properties/{id}`: curate a property's fields or managed application link.
- `POST /api/infrastructure/properties/{id}/application`: explicitly create/reuse an internal managed application.

Every route requires the administrator session; writes also require the existing CSRF protection. The registry owns `infrastructure_import`, `web_property` and `web_property_run`; there is no infrastructure JSON export under `/data`, no offline browser cache for this view, and no copy of the raw input in Git or images. Keep source files in private storage outside the build context. Tests enforce authenticated access, curation/import behavior and the public-export boundary.
