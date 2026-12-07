import PropTypes from "prop-types";
import { Badge } from "@/components/Brand";
import { figuresReused, freshnessRows } from "@/utils/dataFreshness";
import styles from "../../RepositoryDetail.module.css";

/**
 * How old each part of this repository's data is, so recent work on GitHub
 * can be told apart from an earlier reading.
 */
function DataFreshness({ repository, collectedAt, security, pullRequests }) {
  const rows = freshnessRows({
    repository,
    collectedAt,
    security,
    pullRequests,
  });
  const reused = figuresReused(repository, collectedAt);
  const everyCollection = [
    security?.coverage && "security alerts",
    pullRequests && "pull requests",
  ]
    .filter(Boolean)
    .join(" and ");

  return (
    <section className={styles.freshness} aria-label="Data age">
      <dl className={styles.freshnessList}>
        {rows.map((row) => (
          <div key={row.key} className={styles.freshnessRow}>
            <dt>{row.label}</dt>
            <dd title={row.exact || undefined}>
              {row.age ? (
                <time dateTime={row.at}>
                  {row.age}
                  <span className={styles.freshnessExact}> · {row.exact}</span>
                </time>
              ) : (
                row.missing || "unknown"
              )}
              {row.beforePush && (
                <>
                  {" "}
                  <Badge tone="caution">before the last push</Badge>
                </>
              )}
            </dd>
          </div>
        ))}
      </dl>
      {rows.some((row) => row.beforePush) && (
        <p className={styles.freshnessNote}>
          Checked before the last push, so what that push fixed (alerts, pull
          requests) may not show yet; it will after the next collection.
        </p>
      )}
      {reused && (
        <p className={styles.freshnessNote}>
          Nothing was pushed since the scores and counts were read, so the last
          collection re-used that reading. Changes made on GitHub without a
          push, such as closing a pull request or dismissing an alert, appear in
          them after the next push or a forced refresh
          {everyCollection
            ? `; ${everyCollection} are checked at every collection (times above).`
            : "."}
        </p>
      )}
    </section>
  );
}

DataFreshness.propTypes = {
  repository: PropTypes.object.isRequired,
  collectedAt: PropTypes.string,
  security: PropTypes.object,
  pullRequests: PropTypes.object,
};

export default DataFreshness;
