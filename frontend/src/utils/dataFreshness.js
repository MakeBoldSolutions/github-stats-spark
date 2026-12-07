/**
 * How old each part of a repository's data is.
 *
 * A collection rebuilds the dashboard every time, but it reads a
 * repository's figures (scores, counts, quality) from GitHub again only when
 * something was pushed; otherwise it re-uses the earlier reading. Security
 * alerts and pull requests (self-hosted) are read at every collection. So one
 * "updated" time cannot say whether what you see reflects recent work: each
 * part carries its own time.
 */

const MINUTE = 60 * 1000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
// A reading older than its collection by more than this was re-used.
const REUSED_AFTER = HOUR;
// Rows that read GitHub's current state (not the push-keyed figures).
const CHECKS_GITHUB_STATE = new Set(["security", "pullRequests"]);

function toDate(iso) {
  if (!iso) return null;
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** "just now", "12 min ago", "5 h ago", "3 days ago"; null when unknown. */
export function ageLabel(iso, now = new Date()) {
  const date = toDate(iso);
  if (!date) return null;
  const ms = Math.max(0, now.getTime() - date.getTime());
  if (ms < MINUTE) return "just now";
  if (ms < HOUR) return `${Math.floor(ms / MINUTE)} min ago`;
  if (ms < DAY) return `${Math.floor(ms / HOUR)} h ago`;
  const days = Math.floor(ms / DAY);
  return days === 1 ? "1 day ago" : `${days} days ago`;
}

export function exactTime(iso) {
  const date = toDate(iso);
  return date
    ? date.toLocaleString("en-US", {
        year: "numeric",
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      })
    : null;
}

/**
 * Rows for the drawer, in the order a reader checks them. Rows whose data is
 * not loaded (security and pull requests on the public site) are left out;
 * a missing figures time is shown as not recorded, never hidden.
 */
export function freshnessRows(
  { repository, collectedAt, security, pullRequests },
  now = new Date(),
) {
  const rows = [
    {
      key: "figures",
      label: "Scores and counts read from GitHub",
      at: repository?.figures_fetched_at || null,
      missing: "not recorded (collected before this was tracked)",
    },
    { key: "collected", label: "Last collection", at: collectedAt || null },
    {
      key: "pushed",
      label: "Last push to GitHub",
      at: repository?.pushed_at || null,
    },
  ];
  if (security?.coverage) {
    rows.push({
      key: "security",
      label: "Security alerts checked",
      at: security.coverage.checked_at || null,
      missing: "not checked yet",
    });
  }
  if (pullRequests) {
    rows.push({
      key: "pullRequests",
      label: "Pull requests checked",
      at: pullRequests.checked_at || null,
      missing: "not checked yet",
    });
  }
  const pushed = toDate(repository?.pushed_at);
  return rows.map((row) => {
    const at = toDate(row.at);
    return {
      ...row,
      age: ageLabel(row.at, now),
      exact: exactTime(row.at),
      // A check made before the last push may miss what that push fixed.
      beforePush: Boolean(
        CHECKS_GITHUB_STATE.has(row.key) && at && pushed && at < pushed,
      ),
    };
  });
}

/**
 * True when the last collection re-used an earlier reading of the figures
 * because nothing was pushed since.
 */
export function figuresReused(repository, collectedAt) {
  const read = toDate(repository?.figures_fetched_at);
  const collected = toDate(collectedAt);
  return Boolean(
    read && collected && collected.getTime() - read.getTime() > REUSED_AFTER,
  );
}
