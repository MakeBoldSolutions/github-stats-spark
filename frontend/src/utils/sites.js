import { INTERNAL_CLIENT, repoKey, scopedRepoKeys } from "@/utils/scope";

/** Plain-language failure classes from the website checks. */
export const FAILURE_LABELS = {
  dns: "Name not found (DNS)",
  blocked: "Refused: not a public address",
  connect: "Could not connect",
  tls: "Certificate or TLS problem",
  timeout: "Timed out",
  http: "Error response",
  redirects: "Too many redirects",
};

export const STATE_LABELS = {
  up: "Up",
  down: "Down",
  unknown: "Not checked yet",
  paused: "Paused",
};

export const STATE_TONE = {
  up: "positive",
  down: "critical",
  unknown: "neutral",
  paused: "neutral",
};

export const TLS_LABELS = {
  ok: "Valid",
  warning: "Expires soon",
  critical: "Expires very soon",
  expired: "Expired",
  unknown: "Not read",
};

export const TLS_TONE = {
  ok: "positive",
  warning: "caution",
  critical: "critical",
  expired: "critical",
  unknown: "neutral",
};

export const KIND_LABELS = {
  production: "Production",
  staging: "Staging",
  development: "Development",
};

export const STATE_FILTERS = [
  { value: "down", label: "Down" },
  { value: "up", label: "Up" },
  { value: "unknown", label: "Not checked yet" },
  { value: "paused", label: "Paused" },
];

/**
 * Rows refreshed by "Check now" replace their sites.json rows until the
 * worker writes a file at least as new as that check; then the file wins.
 */
export function withCheckedRows(environments, checked, generatedAt) {
  const since = Date.parse(generatedAt || "") || 0;
  return environments.map((env) => {
    const fresh = checked[env.id];
    const at = Date.parse(fresh?.last_check?.checked_at || "") || 0;
    return fresh && at > since ? { ...env, ...fresh } : env;
  });
}

/** True when `file` is a usable sites.json payload. */
export function isSitesPayload(file) {
  return file?.schema_version === 1 && Array.isArray(file.environments);
}

/** "Contoso / Web / Storefront"; internal work has no client. */
export function applicationPath(env) {
  return [env.client || "Internal", env.project, env.application]
    .filter(Boolean)
    .join(" / ");
}

const appKey = (client, project, application) =>
  [client || "", project || "", application || ""].join("\u0000").toLowerCase();

/**
 * The sites file restricted to `scope`. A client keeps that client's
 * environments. A source, repository or domain filter keeps environments of
 * the applications those repositories are assigned to.
 */
export function scopeSitesFile(file, scope, portfolio) {
  if (!file || !scope) return file;
  const narrowsRepos =
    scope.source || scope.repo || Object.keys(scope.filters || {}).length > 0;
  if (!scope.client && !narrowsRepos) return file;
  let environments = file.environments;
  if (scope.client) {
    const wanted = scope.client.toLowerCase();
    environments = environments.filter(
      (env) => (env.client || INTERNAL_CLIENT).toLowerCase() === wanted,
    );
  }
  if (narrowsRepos) {
    const keys = scopedRepoKeys(portfolio, scope);
    const applications = new Set(
      (portfolio?.repositories || [])
        .filter((repo) => repo.application && keys.has(repoKey(repo.full_name)))
        .map((repo) => appKey(repo.client, repo.project, repo.application)),
    );
    environments = environments.filter((env) =>
      applications.has(appKey(env.client, env.project, env.application)),
    );
  }
  return { ...file, environments };
}

/** Counts for the summary tiles. */
export function siteTotals(environments) {
  const totals = { total: 0, up: 0, down: 0, unknown: 0, paused: 0, tls: 0 };
  for (const env of environments) {
    totals.total += 1;
    totals[env.state] = (totals[env.state] ?? 0) + 1;
    if (["warning", "critical", "expired"].includes(env.tls?.level)) {
      totals.tls += 1;
    }
  }
  return totals;
}

const STATE_ORDER = ["down", "unknown", "up", "paused"];

/** Down first, then by application path and environment kind. */
export function sortEnvironments(environments) {
  const kinds = Object.keys(KIND_LABELS);
  return [...environments].sort(
    (a, b) =>
      STATE_ORDER.indexOf(a.state) - STATE_ORDER.indexOf(b.state) ||
      applicationPath(a).localeCompare(applicationPath(b)) ||
      kinds.indexOf(a.kind) - kinds.indexOf(b.kind) ||
      a.url.localeCompare(b.url),
  );
}

/** True when `env` belongs to the repository `fullName` (any case). */
export const siteHasRepository = (env, fullName) =>
  (env.repositories || []).some((name) => repoKey(name) === repoKey(fullName));

export function filterEnvironments(
  environments,
  { state = "", kind = "", repository = "" },
) {
  return sortEnvironments(
    environments.filter(
      (env) =>
        (!state || env.state === state) &&
        (!kind || env.kind === kind) &&
        (!repository || siteHasRepository(env, repository)),
    ),
  );
}

/** The monitored sites of one repository, down first. */
export const sitesForRepository = (file, fullName) =>
  file && fullName
    ? sortEnvironments(
        file.environments.filter((env) => siteHasRepository(env, fullName)),
      )
    : [];

/** Every repository named by a site, for the repository filter. */
export function siteRepositoryOptions(environments) {
  const names = new Map();
  for (const env of environments) {
    for (const name of env.repositories || []) names.set(repoKey(name), name);
  }
  return [...names.values()]
    .sort((a, b) => a.localeCompare(b))
    .map((name) => ({ value: name, label: name }));
}

/** "99.65%" or "—" when there were no checks in the window. */
export const formatPercent = (value) =>
  value === null || value === undefined ? "—" : `${value}%`;

export const formatMs = (value) =>
  value === null || value === undefined ? "—" : `${value} ms`;

/** What went wrong, for a down environment's last check. */
export function failureText(check) {
  if (!check || check.up) return "";
  const label = FAILURE_LABELS[check.failure] || "Check failed";
  return check.detail && check.failure !== "http"
    ? `${label}: ${check.detail}`
    : check.detail || label;
}

/** Open and recent incidents across environments, newest first. */
export function recentIncidents(environments, limit = 20) {
  return environments
    .flatMap((env) =>
      (env.incidents || []).map((incident) => ({
        ...incident,
        environment: env,
      })),
    )
    .sort((a, b) => b.started_at.localeCompare(a.started_at))
    .slice(0, limit);
}

/** Flat rows for CSV/JSON export, one per environment. */
export function siteExportRows(environments) {
  return environments.map((env) => ({
    application: applicationPath(env),
    kind: env.kind,
    url: env.url,
    state: env.state,
    failure: failureText(env.last_check),
    status_code: env.last_check?.status_code ?? null,
    response_ms: env.last_check?.response_ms ?? null,
    uptime_24h: env.uptime?.["24h"]?.percent ?? null,
    uptime_7d: env.uptime?.["7d"]?.percent ?? null,
    uptime_30d: env.uptime?.["30d"]?.percent ?? null,
    certificate_expires_at: env.tls?.expires_at ?? null,
    checked_at: env.last_check?.checked_at ?? null,
  }));
}

export const SITE_EXPORT_COLUMNS = [
  ["application", "Application"],
  ["kind", "Environment"],
  ["url", "URL"],
  ["state", "State"],
  ["failure", "Failure"],
  ["status_code", "Status code"],
  ["response_ms", "Response ms"],
  ["uptime_24h", "Uptime 24h %"],
  ["uptime_7d", "Uptime 7d %"],
  ["uptime_30d", "Uptime 30d %"],
  ["certificate_expires_at", "Certificate expires"],
  ["checked_at", "Last checked"],
].map(([key, label]) => ({ key, label }));
