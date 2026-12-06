import { useMemo, useState } from "react";
import PropTypes from "prop-types";
import { Badge, Card } from "@/components/Brand";
import DataTable from "@/components/Common/DataTable";
import ExportButton from "@/components/Common/ExportButton";
import FilterBar from "@/components/Common/FilterBar";
import { KIND_LABELS } from "@/components/Admin/BaselineEditor";
import {
  ASSURANCE_EXPORT_COLUMNS,
  GATE_LABELS,
  GATE_TONE,
  SIDES,
  STATE_LABELS,
  STATE_TONE,
  assuranceExportRows,
  assuranceTotals,
  filterAssurance,
} from "@/utils/assurance";
import styles from "./MaintenanceView.module.css";

const options = (entries) =>
  entries.map(([value, label]) => ({ value, label }));

/** The classified checks behind one conclusion, with each one's basis. */
function Evidence({ checks }) {
  if (!checks?.length) return null;
  return (
    <details>
      <summary className={styles.muted}>
        {checks.length} check{checks.length === 1 ? "" : "s"}
      </summary>
      <ul className={styles.evidence}>
        {checks.map((check, index) => (
          <li key={`${check.name}-${index}`}>
            {check.url ? (
              <a href={check.url} target="_blank" rel="noopener noreferrer">
                {check.name}
              </a>
            ) : (
              check.name
            )}{" "}
            ({check.result || "no result"}): {check.kinds.join(", ")}
            <span className={styles.muted}> — {check.basis}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

Evidence.propTypes = { checks: PropTypes.array };

function Side({ side }) {
  if (!side) return <span className={styles.muted}>—</span>;
  return (
    <>
      <Badge tone={STATE_TONE[side.state] || "neutral"}>
        {STATE_LABELS[side.state] || side.state}
      </Badge>
      {side.state === "stale" && side.last_result && (
        <span className={styles.muted}>
          last {STATE_LABELS[side.last_result]?.toLowerCase()}
        </span>
      )}
      {side.age_days != null && (
        <span className={styles.muted}>{side.age_days} days ago</span>
      )}
      {side.pull_request && (
        <a
          href={side.pull_request.url}
          target="_blank"
          rel="noopener noreferrer"
          className={styles.muted}
        >
          #{side.pull_request.number}
        </a>
      )}
      {side.detail && <span className={styles.muted}>{side.detail}</span>}
      <Evidence checks={side.checks} />
    </>
  );
}

Side.propTypes = { side: PropTypes.object };

const columns = [
  {
    key: "full_name",
    header: "Repository",
    render: (row) => (
      <>
        <a
          href={row.html_url}
          target="_blank"
          rel="noopener noreferrer"
          className={styles.strong}
        >
          {row.full_name}
        </a>
        <span className={styles.muted}>
          {row.baseline.not_applicable
            ? "Validation not applicable"
            : [KIND_LABELS[row.baseline.kind], row.baseline.core_function]
                .filter(Boolean)
                .join(": ") || "No baseline recorded"}
        </span>
        {row.read_status !== "available" && (
          <span className={styles.muted}>
            Last read: {row.read_status} ({row.read_reason})
          </span>
        )}
      </>
    ),
  },
  ...Object.entries(SIDES).map(([key, header]) => ({
    key,
    header,
    render: (row) => <Side side={row[key]} />,
  })),
  {
    key: "auto_merge",
    header: "Auto-merge gate",
    render: ({ auto_merge: gate }) => (
      <>
        <Badge tone={GATE_TONE[gate.state] || "neutral"}>
          {GATE_LABELS[gate.state] || gate.state}
        </Badge>
        {gate.missing.length > 0 && (
          <span className={styles.muted}>
            Required checks lack: {gate.missing.join(" and ")}
          </span>
        )}
        <span className={styles.muted}>
          Required:{" "}
          {gate.required.length
            ? gate.required
                .map((r) => `${r.name} (${r.kinds.join(", ")})`)
                .join("; ")
            : "none"}
        </span>
      </>
    ),
  },
];

/**
 * Whether each repository's core function is protected: do tests run on pull
 * requests and on the default branch, how recent the result is, and whether
 * automatic merging is gated on a build and a test. Missing or unclassified
 * evidence is never shown as passed.
 */
function AssuranceView({ file, onToast }) {
  const [filters, setFilters] = useState({ side: "", state: "", gate: "" });
  const set = (key) => (value) =>
    setFilters((previous) => ({ ...previous, [key]: value }));
  const totals = useMemo(() => assuranceTotals(file.repositories), [file]);
  const rows = useMemo(
    () => filterAssurance(file.repositories, filters),
    [file, filters],
  );

  return (
    <>
      <div className={styles.summaryGrid}>
        {[
          ["Tests pass on pull requests", totals.prTestsPassed],
          ["Tests pass on the default branch", totals.defaultTestsPassed],
          ["No tests found", totals.noTests],
          ["Auto-merge without build and test", totals.gateGaps],
          ["Baselines recorded", totals.baselines],
        ].map(([label, value]) => (
          <Card key={label} padding="md" className={styles.tile}>
            <span className={styles.summaryLabel}>{label}</span>
            <strong className={styles.summaryValue}>{value}</strong>
          </Card>
        ))}
      </div>

      <Card padding="none">
        <div className={styles.tableHeader}>
          <h3 id="assurance-heading">Functional assurance</h3>
        </div>
        <p className={styles.notice}>
          Checks are classified by the job kinds declared in each
          repository&apos;s baseline (Admin → Repositories), then by job-name
          rules; a name that matches no rule is never counted as a test. A
          default-branch result older than {file.stale_days || 30} days is
          stale. Automatic merging needs a build and a test among the required
          checks.
        </p>
        <FilterBar
          label="Functional assurance filters"
          fields={[
            {
              id: "fa-side",
              label: "Where",
              value: filters.side,
              onChange: set("side"),
              allLabel: "Pull requests or default branch",
              options: options(Object.entries(SIDES)),
            },
            {
              id: "fa-state",
              label: "Assurance state",
              value: filters.state,
              onChange: set("state"),
              allLabel: "Any",
              options: options(Object.entries(STATE_LABELS)),
            },
            {
              id: "fa-gate",
              label: "Auto-merge gate",
              value: filters.gate,
              onChange: set("gate"),
              allLabel: "Any",
              options: options(Object.entries(GATE_LABELS)),
            },
          ]}
        >
          <ExportButton
            data={assuranceExportRows(rows)}
            columns={ASSURANCE_EXPORT_COLUMNS}
            filename="functional-assurance"
            noun="repositories"
            jsonDescription="Functional assurance per repository"
            disabled={rows.length === 0}
            onToast={onToast}
          />
        </FilterBar>
        <DataTable
          labelledBy="assurance-heading"
          caption={`Showing ${rows.length} repositor${rows.length === 1 ? "y" : "ies"}`}
          columns={columns}
          rows={rows}
          rowKey={(row) => row.full_name}
          emptyMessage="No repositories match these filters."
          minWidth={1080}
        />
      </Card>
    </>
  );
}

AssuranceView.propTypes = {
  file: PropTypes.shape({
    stale_days: PropTypes.number,
    repositories: PropTypes.array.isRequired,
  }).isRequired,
  onToast: PropTypes.func,
};

export default AssuranceView;
