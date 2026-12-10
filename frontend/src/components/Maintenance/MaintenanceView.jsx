import { useMemo, useState } from "react";
import PropTypes from "prop-types";
import { Card } from "@/components/Brand";
import DataTable from "@/components/Common/DataTable";
import ExportButton from "@/components/Common/ExportButton";
import FilterBar from "@/components/Common/FilterBar";
import {
  CHECK_LABELS,
  GROUPS,
  PR_EXPORT_COLUMNS,
  SORTS,
  ecosystemLabel,
  ecosystemOf,
  filterPullRequests,
  groupPullRequests,
  pullRequestExportRows,
  pullRequestTotals,
  sortPullRequests,
} from "@/utils/pullRequests";
import { pullRequestColumns, repositoryColumns } from "./pullRequestColumns";
import AssuranceView from "./AssuranceView";
import InboxView from "./InboxView";
import styles from "./MaintenanceView.module.css";

const options = (entries) =>
  entries.map(([value, label]) => ({ value, label }));

/**
 * Every pull request across the repositories in scope, with its checks,
 * mergeability, update detail and the last time a person acted on it, plus
 * each repository's read state, required checks, default-branch workflows and
 * latest release. Facts only: what to do with a pull request is decided
 * elsewhere.
 */
function MaintenanceView({ file, assurance, onToast, admin = false }) {
  const [filters, setFilters] = useState({
    state: "open",
    author: "",
    ecosystem: "",
    checks: "",
    conflicts: "",
    size: "",
  });
  const [sort, setSort] = useState("oldest");
  const [group, setGroup] = useState("");
  const set = (key) => (value) =>
    setFilters((previous) => ({ ...previous, [key]: value }));

  const totals = useMemo(() => pullRequestTotals(file.pull_requests), [file]);
  const ecosystems = useMemo(
    () =>
      [...new Set(file.pull_requests.map(ecosystemOf).filter(Boolean))].sort(),
    [file],
  );
  const rows = useMemo(
    () =>
      sortPullRequests(filterPullRequests(file.pull_requests, filters), sort),
    [file, filters, sort],
  );
  const grouped = useMemo(() => groupPullRequests(rows, group), [rows, group]);
  const unread = file.repositories.filter((r) => r.status !== "available");
  const inScope = useMemo(
    () => file.repositories.map((r) => r.full_name),
    [file],
  );

  return (
    <div className={styles.layout}>
      {admin && <InboxView repositories={inScope} onToast={onToast} />}

      <div className={styles.summaryGrid}>
        {[
          ["Open pull requests", totals.open],
          ["From Dependabot", totals.dependabot],
          ["Checks failing", totals.failing],
          ["With conflicts", totals.conflicts],
          ["No person in 14 days", totals.idle],
        ].map(([label, value]) => (
          <Card key={label} padding="md" className={styles.tile}>
            <span className={styles.summaryLabel}>{label}</span>
            <strong className={styles.summaryValue}>{value}</strong>
          </Card>
        ))}
      </div>

      <p className={styles.notice}>
        {file.repositories.length} repositories in scope
        {unread.length > 0 &&
          `, ${unread.length} not read on the last attempt (see Repositories below)`}
        . A person&apos;s activity is any review, comment, push, label or merge
        setting by someone other than a bot; Dependabot rebasing its own pull
        request does not count. Closed pull requests are shown for{" "}
        {file.closed_shown_days || 90} days.
      </p>

      <Card padding="none">
        <div className={styles.tableHeader}>
          <h3 id="pull-requests-heading">Pull requests</h3>
        </div>
        <FilterBar
          label="Pull request filters"
          fields={[
            {
              id: "pr-state",
              label: "State",
              value: filters.state,
              onChange: set("state"),
              allLabel: "Open and recently closed",
              options: options([
                ["open", "Open"],
                ["closed", "Closed or merged"],
              ]),
            },
            {
              id: "pr-author",
              label: "Author",
              value: filters.author,
              onChange: set("author"),
              allLabel: "Anyone",
              options: options([
                ["bot", "Bots"],
                ["person", "People"],
              ]),
            },
            {
              id: "pr-ecosystem",
              label: "Ecosystem",
              value: filters.ecosystem,
              onChange: set("ecosystem"),
              allLabel: "All",
              options: [
                ...ecosystems.map((e) => ({
                  value: e,
                  label: ecosystemLabel(e),
                })),
                { value: "none", label: "Not a dependency update" },
              ],
            },
            {
              id: "pr-size",
              label: "Update size",
              value: filters.size,
              onChange: set("size"),
              allLabel: "Any",
              options: options([
                ["major", "Major"],
                ["minor", "Minor"],
                ["patch", "Patch"],
              ]),
            },
            {
              id: "pr-checks",
              label: "Checks",
              value: filters.checks,
              onChange: set("checks"),
              allLabel: "Any",
              options: options(Object.entries(CHECK_LABELS)),
            },
            {
              id: "pr-conflicts",
              label: "Conflicts",
              value: filters.conflicts,
              onChange: set("conflicts"),
              allLabel: "Any",
              options: options([["yes", "Has conflicts"]]),
            },
            {
              id: "pr-sort",
              label: "Sort",
              value: sort,
              onChange: (value) => setSort(value || "oldest"),
              allLabel: SORTS.oldest.label,
              options: options(
                Object.entries(SORTS)
                  .filter(([key]) => key !== "oldest")
                  .map(([key, s]) => [key, s.label]),
              ),
            },
            {
              id: "pr-group",
              label: "Group by",
              value: group,
              onChange: setGroup,
              allLabel: GROUPS[""].label,
              options: options(
                Object.entries(GROUPS)
                  .filter(([key]) => key)
                  .map(([key, g]) => [key, g.label]),
              ),
            },
          ]}
        >
          <ExportButton
            data={pullRequestExportRows(rows)}
            columns={PR_EXPORT_COLUMNS}
            filename="pull-requests"
            noun="pull requests"
            jsonDescription="Pull requests with checks and update detail"
            disabled={rows.length === 0}
            onToast={onToast}
          />
        </FilterBar>
        {grouped.map(([label, items]) => (
          <div key={label || "all"}>
            {label && (
              <h4 className={styles.groupHeading}>
                {label} ({items.length})
              </h4>
            )}
            <DataTable
              labelledBy="pull-requests-heading"
              caption={`Showing ${items.length} pull request${items.length === 1 ? "" : "s"}${label ? ` in ${label}` : ""}`}
              columns={pullRequestColumns}
              rows={items}
              rowKey={(pr) => `${pr.repository}#${pr.number}`}
              emptyMessage="No pull requests match these filters."
              minWidth={1080}
            />
          </div>
        ))}
      </Card>

      <Card padding="none">
        <div className={styles.tableHeader}>
          <h3 id="pr-repositories-heading">Repositories</h3>
        </div>
        <DataTable
          labelledBy="pr-repositories-heading"
          caption={`${file.repositories.length} repositor${file.repositories.length === 1 ? "y" : "ies"}`}
          columns={repositoryColumns}
          rows={file.repositories}
          rowKey={(repo) => repo.full_name}
          emptyMessage="No repositories in this scope."
          minWidth={980}
        />
      </Card>

      {assurance && <AssuranceView file={assurance} onToast={onToast} />}
    </div>
  );
}

MaintenanceView.propTypes = {
  file: PropTypes.shape({
    generated_at: PropTypes.string,
    closed_shown_days: PropTypes.number,
    repositories: PropTypes.array.isRequired,
    pull_requests: PropTypes.array.isRequired,
  }).isRequired,
  assurance: PropTypes.object,
  onToast: PropTypes.func,
  admin: PropTypes.bool,
};

export default MaintenanceView;
