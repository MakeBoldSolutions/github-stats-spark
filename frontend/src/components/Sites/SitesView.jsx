import { useCallback, useMemo, useState } from "react";
import PropTypes from "prop-types";
import { Card } from "@/components/Brand";
import DataTable from "@/components/Common/DataTable";
import ExportButton from "@/components/Common/ExportButton";
import FilterBar from "@/components/Common/FilterBar";
import {
  KIND_LABELS,
  SITE_EXPORT_COLUMNS,
  STATE_FILTERS,
  failureText,
  filterEnvironments,
  recentIncidents,
  siteExportRows,
  siteRepositoryOptions,
  siteTotals,
  withCheckedRows,
} from "@/utils/sites";
import { adminApi } from "@/services/adminApi";
import { repoKey } from "@/utils/scope";
import {
  environmentColumns,
  incidentColumns,
  incidentKey,
  shortUrl,
} from "./siteColumns";
import styles from "./SitesView.module.css";

/**
 * Website availability for the environments in scope: totals, a filterable
 * list with state, response, uptime and certificate, and recent incidents.
 * Uptime is what this server observed, not a service level. A down site can
 * be checked on demand (admin session); its row shows that result until the
 * worker's next export catches up.
 */
function SitesView({
  file,
  onToast,
  onOpenRepository,
  repository = "",
  onRepositoryChange,
}) {
  const [filters, setFilters] = useState({ state: "", kind: "" });
  const [checked, setChecked] = useState({});
  const [checking, setChecking] = useState(() => new Set());
  const set = (key) => (value) =>
    setFilters((previous) => ({ ...previous, [key]: value }));

  const environments = useMemo(
    () => withCheckedRows(file.environments, checked, file.generated_at),
    [file, checked],
  );
  const totals = useMemo(() => siteTotals(environments), [environments]);
  const rows = useMemo(
    () => filterEnvironments(environments, { ...filters, repository }),
    [environments, filters, repository],
  );
  const repositoryOptions = useMemo(
    () => siteRepositoryOptions(environments),
    [environments],
  );
  const incidents = useMemo(
    () => recentIncidents(environments),
    [environments],
  );

  const checkNow = useCallback(
    async (env) => {
      const name = shortUrl(env.url);
      setChecking((previous) => new Set(previous).add(env.id));
      try {
        await adminApi.session(); // supplies the CSRF token for the request
        const row = await adminApi.checkEnvironment(env.id);
        setChecked((previous) => ({ ...previous, [env.id]: row }));
        if (row.state === "up") {
          onToast?.(`${name} is up`, "success");
        } else {
          onToast?.(
            `${name} is still down: ${failureText(row.last_check) || "check failed"}`,
            "error",
          );
        }
      } catch (error) {
        onToast?.(
          error.status === 401
            ? "Sign in under Admin to check a site."
            : `Could not check ${name}: ${error.message}`,
          "error",
        );
      } finally {
        setChecking((previous) => {
          const next = new Set(previous);
          next.delete(env.id);
          return next;
        });
      }
    },
    [onToast],
  );
  const columns = useMemo(
    () => environmentColumns({ onCheck: checkNow, checking, onOpenRepository }),
    [checkNow, checking, onOpenRepository],
  );
  const minutes = Math.round((file.interval_seconds || 0) / 60);

  if (file.environments.length === 0) {
    return (
      <p className="text-muted" role="status">
        No websites are registered in this scope. Add an environment to an
        application under Admin, Sites.
      </p>
    );
  }

  return (
    <div className={styles.layout}>
      <div className={styles.summaryGrid}>
        {[
          ["Environments", totals.total],
          ["Up", totals.up],
          ["Down", totals.down],
          ["Not checked yet", totals.unknown],
          ["Certificates expiring", totals.tls],
        ].map(([label, value]) => (
          <Card key={label} padding="md" className={styles.tile}>
            <span className={styles.summaryLabel}>{label}</span>
            <strong className={styles.summaryValue}>{value}</strong>
          </Card>
        ))}
      </div>

      <p className={styles.notice}>
        Uptime is {file.vantage || "observed from this host"}
        {minutes > 0 &&
          `, checked every ${minutes} minute${minutes === 1 ? "" : "s"}`}
        . It is not a service level: an outage of this server&apos;s network
        shows here as downtime.
      </p>

      <Card padding="none">
        <div className={styles.tableHeader}>
          <h3 id="sites-heading">Environments</h3>
        </div>
        <FilterBar
          label="Site filters"
          fields={[
            {
              id: "site-state",
              label: "State",
              value: filters.state,
              onChange: set("state"),
              allLabel: "All states",
              options: STATE_FILTERS,
            },
            {
              id: "site-kind",
              label: "Environment",
              value: filters.kind,
              onChange: set("kind"),
              allLabel: "All environments",
              options: Object.entries(KIND_LABELS).map(([value, label]) => ({
                value,
                label,
              })),
            },
            ...(repositoryOptions.length > 0 && onRepositoryChange
              ? [
                  {
                    id: "site-repository",
                    label: "Repository",
                    // the option's spelling, whatever case the caller used
                    value:
                      repositoryOptions.find(
                        (option) =>
                          repoKey(option.value) === repoKey(repository),
                      )?.value ?? repository,
                    onChange: onRepositoryChange,
                    allLabel: "All repositories",
                    options: repositoryOptions,
                  },
                ]
              : []),
          ]}
        >
          <ExportButton
            data={siteExportRows(rows)}
            columns={SITE_EXPORT_COLUMNS}
            filename="site-availability"
            noun="environments"
            jsonDescription="Environment availability rows"
            disabled={rows.length === 0}
            onToast={onToast}
          />
        </FilterBar>
        <DataTable
          labelledBy="sites-heading"
          caption={`Showing ${rows.length} environment${rows.length === 1 ? "" : "s"}`}
          columns={columns}
          rows={rows}
          rowKey={(env) => env.id}
          emptyMessage="No environments match these filters."
          minWidth={980}
        />
      </Card>

      <Card padding="none">
        <div className={styles.tableHeader}>
          <h3 id="incidents-heading">Incidents</h3>
        </div>
        <p className={`${styles.notice} ${styles.inset}`}>
          An incident starts after two failed checks in a row and ends at the
          first successful one.
        </p>
        <DataTable
          labelledBy="incidents-heading"
          caption={`${incidents.length} recent incident${incidents.length === 1 ? "" : "s"}`}
          columns={incidentColumns}
          rows={incidents}
          rowKey={incidentKey}
          emptyMessage="No incidents recorded."
          minWidth={720}
        />
      </Card>
    </div>
  );
}

SitesView.propTypes = {
  file: PropTypes.shape({
    generated_at: PropTypes.string,
    interval_seconds: PropTypes.number,
    vantage: PropTypes.string,
    environments: PropTypes.array.isRequired,
  }).isRequired,
  onToast: PropTypes.func,
  onOpenRepository: PropTypes.func,
  /** Show only this repository's sites ("" for all). */
  repository: PropTypes.string,
  onRepositoryChange: PropTypes.func,
};

export default SitesView;
