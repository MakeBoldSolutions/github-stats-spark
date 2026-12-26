# Automatic VM and Cloudflare inventory

The private Docker dashboard accepts schema-2 reports from registered VMs. Its
worker reads Cloudflare independently. No incoming VM management port is needed.
This feature synchronizes inventory; it does not install application releases or
automatically download new VM Tools binaries.

## Dashboard deployment

Rebuild the existing stack with `docker compose up -d --build`, retaining its
config volume, existing secrets and normal Compose overrides. Opening the registry
applies an additive migration and retains the existing pre-migration backup.

Add these variables to the stack environment once:

```dotenv
SPARK_CLOUDFLARE_TOKEN=<read-only token>
SPARK_CLOUDFLARE_ZONE_IDS=<comma-separated zone IDs>
SPARK_CLOUDFLARE_INTERVAL_SECONDS=1800
```

Give the token DNS Read and Dynamic URL Redirects Read for the selected zones.
The collector requests every page of A/AAAA/CNAME records and the Single Redirects
entrypoint. It does not collect Workers routing, Bulk Redirects, Page Rules or
Pages deployments. Zone rules are displayed as configuration, not proof a rule
matches a particular URL. Public availability checks remain independent.

## Reaching the dashboard from a VM outside the LAN

The uploader needs HTTPS with a trusted certificate. If the VM is not on the LAN, publish one
hostname through an outbound tunnel such as Cloudflare Tunnel, within the limits of the
constitution's machine reporting endpoint rule (Principle VII):

1. First add an edge firewall rule for the hostname that blocks every request unless it comes from
   the VM's outbound address and its path is `/api/session`, `/api/infrastructure/agents` or
   `/api/infrastructure/agent-reports`.
2. Then add the tunnel route to the dashboard's web port for those same paths, and the DNS record.
3. Check that another network is refused, and that `/` and `/data/` are refused from the VM.

Sign-in and registration are only used during setup. If the VM's address changes, reports queue
until the rule is updated.

## One-time VM setup

Build a PRIVATE VM Tools package with the existing owner mapping and baseline:
`tools\Build-IISVmTools.ps1 -PrivateConfigDirectory .\config` in vm-ops.
Install it with Install.cmd. In elevated Windows PowerShell, run from its installed
version folder:

```powershell
.\Register-IISStatsSparkSync.ps1 -Endpoint 'https://PRIVATE-DASHBOARD/api/infrastructure/agent-reports'
```

Use the reachable private self-hosted dashboard, not the public GitHub Pages
hostname. Setup prompts for the dashboard administrator credentials once, exports
the current inventory, registers its server/computer/property keys and signs out.
The administrator password and session are not saved. An independently obtained
agent credential can instead be entered with `-UseAgentToken`.

The `StatsSpark-IIS-Inventory` scheduled task runs as SYSTEM every 15 minutes,
including when the owner is logged out. Only the allowlisted inventory is uploaded.
Its credential is protected with Windows machine DPAPI inside the existing private
config directory. Keep that directory restricted to SYSTEM, administrators and
the operator. The task reads `tools\current.json`, so installing a newer tools
package automatically selects the new exporter without changing the task.

Reports are saved before upload and delivered oldest first. Network failures keep
the reports for retry. A 422 report rejection renames that report to `.json.rejected`
and reports task failure; later runs can proceed. Review retained rejected reports
locally for identity/schema/timestamp problems. Rerun setup after intentionally
adding site identities; it rotates the credential and updates the approved keys.
Monitor queue disk usage during prolonged outages; reports and empty queue folders
are retained locally and no automatic retention pruning is implemented.

To report immediately after an operation:

```powershell
& C:\Deploy\tools\Sync-IISStatsSpark.ps1
```

To disconnect, disable/unregister the scheduled task and revoke the agent using
the authenticated `DELETE /api/infrastructure/agents/{server_key}` endpoint.
Agent creation/rotation uses authenticated `POST /api/infrastructure/agents`
with `{key, computer_name, property_keys}` and the normal session CSRF token.
The returned token is shown only once. Agent ingestion uses Bearer authentication
at `POST /api/infrastructure/agent-reports`; it cannot curate properties, control
IIS or authenticate as an administrator.

## Freshness

Sites reloads every minute. VM observations older than one hour are stale;
Cloudflare observations older than two hours are stale. Unknown means no dated
observation exists. Receiving an old report does not make the VM fresh. Failed
Cloudflare requests retain the previous observations and expose collector failure
without advancing their timestamps. Reimports preserve curated property decisions.
Private infrastructure and credentials never enter public Pages exports.

## Rollout checks

After registering one VM, confirm its task result, a fresh VM timestamp in Sites,
and fresh Cloudflare timestamps after the collector runs. Temporarily disconnect
network access to verify queued reports deliver after recovery. The task uses HTTPS
with certificate validation and refuses redirects. If Cloudflare Access protects
the dashboard, its service authentication is an additional integration requirement;
this uploader currently supports direct HTTPS with the Stats Spark agent token.
