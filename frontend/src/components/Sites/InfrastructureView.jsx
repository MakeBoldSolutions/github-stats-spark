import { useCallback, useEffect, useState } from "react";
import { Button, Card } from "@/components/Brand";
import DataTable from "@/components/Common/DataTable";
import { adminApi } from "@/services/adminApi";
import { filterProperties, PROPERTY_STATUSES } from "@/utils/infrastructure";
import InventoryImport from "./InventoryImport";
import PropertyEditor from "./PropertyEditor";
import styles from "./Infrastructure.module.css";

export default function InfrastructureView() {
  const [data, setData] = useState(null);
  const [tree, setTree] = useState([]);
  const [message, setMessage] = useState("");
  const [unauthorized, setUnauthorized] = useState(false);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [selected, setSelected] = useState(null);
  const signedOut = useCallback(() => {
    setUnauthorized(true);
    setData(null);
    setTree([]);
  }, []);
  const load = useCallback(async () => {
    try {
      const [inventory, portfolio] = await Promise.all([
        adminApi.infrastructure(),
        adminApi.portfolio(),
      ]);
      setData(inventory);
      setTree(portfolio);
      setMessage("");
      setUnauthorized(false);
    } catch (error) {
      if (error.status === 401) signedOut();
      else setMessage(`Could not load web properties: ${error.message}`);
    }
  }, [signedOut]);
  useEffect(() => {
    load();
    const timer = setInterval(load, 60000);
    return () => clearInterval(timer);
  }, [load]);
  const updated = async (inventory) => {
    setData(inventory);
    setTree(await adminApi.portfolio());
  };
  if (unauthorized)
    return (
      <p>
        Sign in under <a href="#admin">Admin</a> to view your private web
        properties.
      </p>
    );
  const properties = data?.properties || [];
  const rows = filterProperties(properties, search, status);
  const current = properties.find((property) => property.id === selected);
  const columns = [
    {
      key: "freshness",
      header: "Inventory freshness",
      render: (p) => (
        <div>
          <div>VM: {p.freshness?.vm?.status || "unknown"}</div>
          <small>
            {p.freshness?.vm?.observed_at || "No automatic VM observation"}
          </small>
          {p.facts.hostnames.map((h) => (
            <div key={h.hostname}>
              {h.hostname}: Cloudflare {h.cloud_freshness?.status || "unknown"}
              {h.cloud_freshness?.observed_at && (
                <small> ({h.cloud_freshness.observed_at})</small>
              )}
            </div>
          ))}
        </div>
      ),
    },
    {
      key: "name",
      header: "Property",
      render: (p) => (
        <Button variant="ghost" onClick={() => setSelected(p.id)}>
          {p.name}
        </Button>
      ),
    },
    {
      key: "repository",
      header: "Source repository",
      render: (p) =>
        p.repository_name ? (
          <a
            href={`https://github.com/${p.repository_name}`}
            target="_blank"
            rel="noreferrer"
          >
            {p.repository_name}
          </a>
        ) : (
          `Needs review (${p.facts.repository_relationship.confidence})`
        ),
    },
    {
      key: "hostnames",
      header: "Public addresses",
      render: (p) => (
        <div className={styles.stacked}>
          {p.facts.hostnames.map((h) => (
            <span key={h.hostname}>{h.hostname}</span>
          ))}
        </div>
      ),
    },
    {
      key: "hosting",
      header: "IIS directory / DNS",
      render: (p) => (
        <div className={styles.stacked}>
          <code>{p.facts.iis.physical_path}</code>
          <span>
            {
              p.facts.hostnames.filter(
                (h) => h.cloudflare || h.cloud_observation?.dns_records?.length,
              ).length
            }
            /{p.facts.hostnames.length} DNS records verified
          </span>
        </div>
      ),
    },
    {
      key: "status",
      header: "Lifecycle / live checks",
      render: (p) => (
        <div className={styles.stacked}>
          <strong>{PROPERTY_STATUSES[p.status]}</strong>
          <span>
            {p.monitoring.length
              ? [...new Set(p.monitoring.map((m) => m.state))].join(", ")
              : "Not monitored"}
          </span>
        </div>
      ),
    },
    { key: "next_action", header: "Next action" },
  ];
  return (
    <div className={styles.layout}>
      <div>
        <h3>All web properties</h3>
        <p>
          One inventory connecting code, public addresses and hosting. This list
          covers all imported properties; availability below follows the
          dashboard scope.
        </p>
      </div>
      <details>
        <summary>Connect automatic VM reporting</summary>
        <p>
          On the VM, open elevated Windows PowerShell in the installed tools
          folder and run Register-IISStatsSparkSync.ps1 with -Endpoint pointing
          to this private dashboard's /api/infrastructure/agent-reports URL.
          Sign in once when prompted. Setup registers this VM and starts
          reporting every 15 minutes; the task follows tools upgrades
          automatically.
        </p>
      </details>
      {data?.collectors?.map((collector) => (
        <p key={collector.name} role="status">
          {collector.name}: {collector.status}. Last successful collection:{" "}
          {collector.last_success_at || "never"}
        </p>
      ))}
      <InventoryImport onImported={load} onUnauthorized={signedOut} />
      {message && <p role="alert">{message}</p>}
      {!data && !message && <p role="status">Loading private inventory…</p>}
      {data && (
        <>
          <div className={styles.tiles}>
            {[
              ["Properties", data.summary.properties],
              ["Hostnames", data.summary.hostnames],
              ["Repository mappings to review", data.summary.needs_mapping],
              ["Redirects pending", data.summary.redirect_pending],
            ].map(([label, value]) => (
              <Card key={label} padding="md">
                <span>{label}</span>
                <strong>{value}</strong>
              </Card>
            ))}
          </div>
          <div className={styles.controls}>
            <label>
              Find a web property
              <input
                type="search"
                value={search}
                placeholder="Name, hostname, repository or directory"
                onChange={(event) => setSearch(event.target.value)}
              />
            </label>
            <label>
              Property lifecycle
              <select
                value={status}
                onChange={(event) => setStatus(event.target.value)}
              >
                <option value="">All states</option>
                {Object.entries(PROPERTY_STATUSES).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <Button variant="secondary" onClick={load}>
              Refresh inventory
            </Button>
          </div>
          {data.imports[0] && (
            <p>
              Latest imported snapshot: {data.imports[0].observed_on}. IIS
              Started is an exported state; live availability requires a
              completed monitor check.
            </p>
          )}
          <DataTable
            columns={columns}
            rows={rows}
            rowKey={(row) => row.id}
            caption={`${rows.length} web properties`}
            emptyMessage="No properties match. Import a snapshot or change your filters."
            minWidth={1050}
          />
          {current && (
            <PropertyEditor
              key={current.id}
              property={current}
              tree={tree}
              onUpdated={updated}
              onUnauthorized={signedOut}
              onClose={() => setSelected(null)}
            />
          )}
        </>
      )}
    </div>
  );
}
