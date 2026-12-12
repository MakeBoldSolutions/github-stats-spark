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

## Snapshot contract

Upload a JSON document under 1 MB with `schema_version: 1`, an ISO `observed_on` date, `visibility: "self-hosted-authenticated-admin-only"`, a `repositories` visibility roster and an `iis_sites` list. This is the reviewed handoff contract implemented in `src/spark/infrastructure/models.py`.

Each site has a stable, server-scoped `inventory_key`, typed `iis` fields, a `hostnames` list with optional Cloudflare records, a `repository_relationship`, `consolidation` and optional `runtime` evidence. Namespace keys by server so two hosts' IIS site IDs cannot collide. Unrecognized input fields are discarded; they are not persisted as arbitrary metadata. DNS target and repository roster data are reduced to the fields needed for property relationships.

Dates and confidence describe the evidence available to the importer. Preview/import performs no network discovery, DNS writes, IIS changes, repository transfers/archives or automatic reassignment of uncertain mappings. Monitoring registration remains an explicit administrator action.

Refresh currently means importing another reviewed snapshot. Scheduled Cloudflare collection and direct ingestion of raw IIS ZIP files are future extensions; the current importer accepts the normalized JSON handoff. Continue using owner-produced IIS exports so no VM account access is required.

## API and storage

- `GET /api/infrastructure`: properties, monitoring associations, counts and recent imports.
- `POST /api/infrastructure/preview`: validate an `inventory` and return its proposed changes.
- `POST /api/infrastructure/imports`: apply the inventory with explicit `private_inventory: true`.
- `PATCH /api/infrastructure/properties/{id}`: curate a property's fields or managed application link.
- `POST /api/infrastructure/properties/{id}/application`: explicitly create/reuse an internal managed application.

Every route requires the administrator session; writes also require the existing CSRF protection. The registry owns `infrastructure_import` and `web_property`; there is no infrastructure JSON export under `/data`, no offline browser cache for this view, and no copy of the raw input in Git or images. Keep source files in private storage outside the build context. Tests enforce authenticated access, curation/import behavior and the public-export boundary.
