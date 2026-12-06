/**
 * Alert history derived from the stored Dependabot alerts: when each alert was
 * opened and closed (GitHub's own timestamps), new and resolved counts, open
 * alerts over time, aging, recurrence and time to remediate.
 *
 * Every function takes `now` explicitly, so the same alerts always give the
 * same result. Only alerts in the file are used: repositories that could not
 * be read contribute nothing, rather than counting as zero.
 */

const DAY_MS = 24 * 60 * 60 * 1000;

export const RECENT_DAYS = 30;

export const AGE_BUCKETS = [
  { key: "under30", label: "Under 30 days", max: 30 },
  { key: "under90", label: "30–89 days", max: 90 },
  { key: "under365", label: "90–364 days", max: 365 },
  { key: "older", label: "A year or more", max: Infinity },
];

const SEVERITIES = ["critical", "high", "medium", "low", "unknown"];

function parse(value) {
  if (!value) return null;
  const time = Date.parse(value);
  return Number.isNaN(time) ? null : time;
}

/** When the alert opened and, unless it is open, when it closed. */
export function lifecycle(alert) {
  const opened = parse(alert.created_at);
  let closed = null;
  if (alert.state === "fixed") closed = parse(alert.fixed_at);
  else if (alert.state === "dismissed") closed = parse(alert.dismissed_at);
  return { opened, closed, open: alert.state === "open" };
}

const days = (ms) => ms / DAY_MS;

/** "new" (opened in the window and still open), "resolved" (closed in the
 * window) or null. */
export function recentChange(alert, now, windowDays = RECENT_DAYS) {
  const { opened, closed, open } = lifecycle(alert);
  const since = now - windowDays * DAY_MS;
  if (open && opened !== null && opened >= since) return "new";
  if (!open && closed !== null && closed >= since && closed <= now) {
    return "resolved";
  }
  return null;
}

const alertKey = (alert) => `${alert.repository}#${alert.number}`;

/**
 * Keys of recurring alerts: an alert seen to reopen, or a later alert for the
 * same advisory, package and manifest in the same repository after an earlier
 * one had closed.
 */
export function recurringAlerts(alerts) {
  const recurring = new Set();
  const groups = new Map();
  for (const alert of alerts) {
    if (alert.reopened_at?.length) recurring.add(alertKey(alert));
    if (!alert.ghsa_id) continue;
    const group = [
      alert.repository,
      alert.ghsa_id,
      alert.package,
      alert.manifest_path,
    ].join("|");
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group).push(alert);
  }
  for (const group of groups.values()) {
    for (const later of group) {
      const opened = lifecycle(later).opened;
      if (opened === null) continue;
      const followsClosed = group.some((earlier) => {
        const { closed } = lifecycle(earlier);
        return earlier !== later && closed !== null && closed <= opened;
      });
      if (followsClosed) recurring.add(alertKey(later));
    }
  }
  return recurring;
}

function percentile(sorted, fraction) {
  if (sorted.length === 0) return null;
  const index = Math.ceil(fraction * sorted.length) - 1;
  return sorted[Math.min(sorted.length - 1, Math.max(0, index))];
}

/** Days from opening to fix, over fixed alerts only (a dismissal is not a
 * remediation). */
export function remediation(alerts) {
  const durations = [];
  for (const alert of alerts) {
    if (alert.state !== "fixed") continue;
    const { opened, closed } = lifecycle(alert);
    if (opened === null || closed === null || closed < opened) continue;
    durations.push(days(closed - opened));
  }
  durations.sort((a, b) => a - b);
  const median =
    durations.length === 0
      ? null
      : durations.length % 2
        ? durations[(durations.length - 1) / 2]
        : (durations[durations.length / 2 - 1] +
            durations[durations.length / 2]) /
          2;
  return {
    count: durations.length,
    medianDays: median,
    p90Days: percentile(durations, 0.9),
  };
}

/** Open alerts by how long they have been open. */
export function aging(alerts, now) {
  const buckets = Object.fromEntries(AGE_BUCKETS.map((b) => [b.key, 0]));
  for (const alert of alerts) {
    const { opened, open } = lifecycle(alert);
    if (!open || opened === null) continue;
    const age = days(now - opened);
    const bucket = AGE_BUCKETS.find((b) => age < b.max);
    buckets[bucket.key] += 1;
  }
  return buckets;
}

function monthStart(time) {
  const date = new Date(time);
  return Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), 1);
}

function nextMonth(time) {
  const date = new Date(time);
  return Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 1);
}

/**
 * One entry per calendar month (UTC), oldest first, ending with the month
 * containing `now`: alerts opened and resolved in the month, and alerts open
 * at its end (or at `now` for the current month), by severity.
 */
export function monthlyTrend(alerts, now, months = 12) {
  let start = monthStart(now);
  for (let i = 1; i < months; i += 1) {
    const date = new Date(start);
    start = Date.UTC(date.getUTCFullYear(), date.getUTCMonth() - 1, 1);
  }
  const lives = alerts
    .map((alert) => ({ ...lifecycle(alert), severity: alert.severity }))
    .filter((life) => life.opened !== null);

  const trend = [];
  for (let from = start; from <= now; from = nextMonth(from)) {
    const to = Math.min(nextMonth(from), now + 1);
    const entry = {
      month: new Date(from).toISOString().slice(0, 7),
      opened: 0,
      resolved: 0,
      open: Object.fromEntries(SEVERITIES.map((s) => [s, 0])),
      openTotal: 0,
    };
    for (const life of lives) {
      if (life.opened >= from && life.opened < to) entry.opened += 1;
      if (life.closed !== null && life.closed >= from && life.closed < to) {
        entry.resolved += 1;
      }
      const openAtEnd =
        life.opened < to && (life.open || (life.closed ?? 0) >= to);
      if (openAtEnd) {
        const severity = SEVERITIES.includes(life.severity)
          ? life.severity
          : "unknown";
        entry.open[severity] += 1;
        entry.openTotal += 1;
      }
    }
    trend.push(entry);
  }
  return trend;
}

/** Everything the history panel shows, for one scoped alert file. */
export function alertHistory(file, now) {
  const alerts = file.alerts;
  let changes = { new: 0, resolved: 0 };
  for (const alert of alerts) {
    const change = recentChange(alert, now);
    if (change) changes = { ...changes, [change]: changes[change] + 1 };
  }
  const recurring = recurringAlerts(alerts);
  const oldest = alerts
    .map((alert) => parse(alert.created_at))
    .filter((time) => time !== null)
    .reduce((min, time) => Math.min(min, time), Infinity);
  const lastRead = file.repositories
    .map((repo) => repo.last_success_at)
    .filter(Boolean)
    .sort()
    .at(-1);
  const changeOf = (alert) =>
    recurring.has(alertKey(alert)) ? "recurring" : recentChange(alert, now);
  return {
    changeOf,
    newCount: changes.new,
    resolvedCount: changes.resolved,
    recurring,
    remediation: remediation(alerts),
    aging: aging(alerts, now),
    trend: monthlyTrend(alerts, now),
    since: Number.isFinite(oldest)
      ? new Date(oldest).toISOString().slice(0, 10)
      : null,
    lastRead: lastRead ?? null,
  };
}
