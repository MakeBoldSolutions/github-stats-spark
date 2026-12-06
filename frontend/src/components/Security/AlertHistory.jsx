import PropTypes from "prop-types";
import { Card } from "@/components/Brand";
import { AGE_BUCKETS, RECENT_DAYS } from "@/utils/alertHistory";
import AlertTrendChart from "./AlertTrendChart";
import styles from "./SecurityView.module.css";

const formatDays = (value) =>
  value === null
    ? "—"
    : `${Math.round(value)} day${Math.round(value) === 1 ? "" : "s"}`;

/**
 * How the alerts in scope have changed over time: new and resolved in the
 * last 30 days, time to fix, recurrence, aging, and a monthly trend.
 */
function AlertHistory({ history, untracked }) {
  const tiles = [
    [`New (${RECENT_DAYS} days)`, history.newCount],
    [`Resolved (${RECENT_DAYS} days)`, history.resolvedCount],
    ["Median time to fix", formatDays(history.remediation.medianDays)],
    ["90% fixed within", formatDays(history.remediation.p90Days)],
    ["Recurring", history.recurring.size],
  ];
  return (
    <Card padding="none" className={styles.panel}>
      <section aria-labelledby="history-heading">
        <h3 id="history-heading">History</h3>
        <p className={styles.notice}>
          {history.since
            ? `From GitHub's alert dates since ${history.since}`
            : "No alert dates yet"}
          {history.lastRead
            ? `; alerts last read ${history.lastRead.slice(0, 10)}.`
            : "."}{" "}
          Time to fix counts fixed alerts only ({history.remediation.count});
          repositories that could not be read are not included.
        </p>
        {untracked?.alerts > 0 && (
          <p className={styles.notice}>
            {untracked.alerts} stored alert
            {untracked.alerts === 1 ? " belongs" : "s belong"} to repositories
            no source collects any more ({untracked.open} open). They are left
            out here and are not counted as resolved.
          </p>
        )}

        <div className={styles.summaryGrid}>
          {tiles.map(([label, value]) => (
            <div key={label} className={styles.historyTile}>
              <span className={styles.summaryLabel}>{label}</span>
              <strong className={styles.historyValue}>{value}</strong>
            </div>
          ))}
        </div>

        <h4 className={styles.subheading}>Open alerts by age</h4>
        <ul className={styles.ageList}>
          {AGE_BUCKETS.map((bucket) => (
            <li key={bucket.key}>
              <span>{bucket.label}</span>{" "}
              <strong>{history.aging[bucket.key]}</strong>
            </li>
          ))}
        </ul>

        <AlertTrendChart trend={history.trend} />
        <details className={styles.trendTable}>
          <summary>Alerts by month as a table</summary>
          <table>
            <caption className="sr-only">Alerts by month</caption>
            <thead>
              <tr>
                <th scope="col">Month</th>
                <th scope="col">Opened</th>
                <th scope="col">Resolved</th>
                <th scope="col">Open at month end</th>
                <th scope="col">Critical</th>
                <th scope="col">High</th>
              </tr>
            </thead>
            <tbody>
              {history.trend.map((entry) => (
                <tr key={entry.month}>
                  <th scope="row">{entry.month}</th>
                  <td>{entry.opened}</td>
                  <td>{entry.resolved}</td>
                  <td>{entry.openTotal}</td>
                  <td>{entry.open.critical}</td>
                  <td>{entry.open.high}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      </section>
    </Card>
  );
}

AlertHistory.propTypes = {
  history: PropTypes.shape({
    newCount: PropTypes.number.isRequired,
    resolvedCount: PropTypes.number.isRequired,
    recurring: PropTypes.instanceOf(Set).isRequired,
    remediation: PropTypes.shape({
      count: PropTypes.number.isRequired,
      medianDays: PropTypes.number,
      p90Days: PropTypes.number,
    }).isRequired,
    aging: PropTypes.object.isRequired,
    trend: PropTypes.array.isRequired,
    since: PropTypes.string,
    lastRead: PropTypes.string,
  }).isRequired,
  untracked: PropTypes.shape({
    alerts: PropTypes.number,
    open: PropTypes.number,
  }),
};

export default AlertHistory;
