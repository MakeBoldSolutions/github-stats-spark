// Helpers for the Maintenance section: the worker's pull request and CI
// evidence (data/maintenance/pull-requests.json, self-hosted only).

import { repoKey } from "@/utils/scope";

export function isPullRequestPayload(file) {
  return (
    file?.schema_version === 1 &&
    Array.isArray(file.pull_requests) &&
    Array.isArray(file.repositories)
  );
}

/** Keep only the repositories (and their pull requests) in scope. */
export function scopePullRequestFile(file, keys) {
  if (!file || !keys) return file;
  return {
    ...file,
    repositories: file.repositories.filter((r) =>
      keys.has(repoKey(r.full_name)),
    ),
    pull_requests: file.pull_requests.filter((p) =>
      keys.has(repoKey(p.repository)),
    ),
  };
}

export const CHECK_LABELS = {
  passing: "Passing",
  failing: "Failing",
  pending: "Running",
  none: "No checks",
};
export const CHECK_TONE = {
  passing: "positive",
  failing: "critical",
  pending: "info",
  none: "caution",
};
export const REQUIRED_LABELS = {
  passing: "Required passing",
  failing: "Required failing",
  pending: "Required running",
  missing: "Required not run",
  none_required: "None required",
};
export const STATE_LABELS = {
  open: "Open",
  merged: "Merged",
  closed: "Closed",
};
export const READ_LABELS = {
  available: "Read",
  partial: "Partly read",
  unauthorized: "No access",
  unavailable: "Unavailable",
  not_checked: "Not checked yet",
};
export const REASON_LABELS = {
  rate_limited: "GitHub rate limit",
  permission_denied: "token cannot read it",
  not_found_or_no_access: "not found or no access",
  connection_unusable: "the source's token is unusable",
  network_error: "GitHub unreachable",
  api_error: "GitHub error",
  truncated: "too many open pull requests to read in one run",
};
export const ECOSYSTEM_LABELS = {
  npm_and_yarn: "npm",
  pip: "Python",
  nuget: "NuGet",
  github_actions: "GitHub Actions",
  docker: "Docker",
  composer: "Composer",
  bundler: "Ruby",
  gomod: "Go",
  cargo: "Rust",
  maven: "Maven",
  gradle: "Gradle",
};

export const authorKind = (pr) => (pr.author_is_bot ? "bot" : "person");
export const ecosystemOf = (pr) => pr.dependency?.ecosystem || "";
export const ecosystemLabel = (value) =>
  ECOSYSTEM_LABELS[value] || value || "Not a dependency update";

/** Text for a pull request's update: package(s), versions and size. */
export function updateSummary(pr) {
  const dep = pr.dependency;
  if (!dep) return "";
  const packages = dep.packages || [];
  if (packages.length === 1) {
    const [p] = packages;
    return `${p.package} ${p.from} → ${p.to}`;
  }
  return packages.length
    ? `${packages.length} packages`
    : dep.group
      ? `${dep.group} group`
      : "";
}

export function filterPullRequests(prs, filters) {
  return prs.filter((pr) => {
    if (filters.state === "open" && pr.state !== "open") return false;
    if (filters.state === "closed" && pr.state === "open") return false;
    if (filters.author && authorKind(pr) !== filters.author) return false;
    if (filters.ecosystem === "none" && pr.dependency) return false;
    if (
      filters.ecosystem &&
      filters.ecosystem !== "none" &&
      ecosystemOf(pr) !== filters.ecosystem
    )
      return false;
    if (filters.checks && pr.check_state !== filters.checks) return false;
    if (filters.conflicts === "yes" && pr.mergeable !== "conflicting")
      return false;
    if (filters.size && pr.dependency?.update_size !== filters.size)
      return false;
    return true;
  });
}

const byNumber = (field, missing) => (a, b) =>
  (b[field] ?? missing) - (a[field] ?? missing);

export const SORTS = {
  oldest: { label: "Oldest first", compare: byNumber("age_days", -1) },
  idle: {
    label: "Longest without a person's activity",
    compare: byNumber("days_since_human_activity", Number.MAX_SAFE_INTEGER),
  },
  newest: {
    label: "Newest first",
    compare: (a, b) => (a.age_days ?? 0) - (b.age_days ?? 0),
  },
  repository: {
    label: "Repository",
    compare: (a, b) =>
      a.repository.localeCompare(b.repository) || a.number - b.number,
  },
};

export function sortPullRequests(prs, sort) {
  return [...prs].sort((SORTS[sort] || SORTS.oldest).compare);
}

const AGE_BANDS = [
  [7, "Up to a week"],
  [30, "Up to a month"],
  [90, "Up to three months"],
  [Infinity, "Older than three months"],
];

export const GROUPS = {
  "": { label: "No grouping" },
  repository: { label: "Repository", of: (pr) => pr.repository },
  author: {
    label: "Author",
    of: (pr) => (pr.author_is_bot ? "Bots" : "People"),
  },
  ecosystem: {
    label: "Ecosystem",
    of: (pr) => ecosystemLabel(ecosystemOf(pr)),
  },
  age: {
    label: "Age",
    of: (pr) => AGE_BANDS.find(([days]) => (pr.age_days ?? 0) <= days)[1],
  },
  checks: {
    label: "Check state",
    of: (pr) => CHECK_LABELS[pr.check_state] || pr.check_state,
  },
  conflicts: {
    label: "Conflicts",
    of: (pr) =>
      pr.mergeable === "conflicting" ? "Has conflicts" : "No conflicts",
  },
};

/** [[group label, pull requests], ...] in first-seen order of the sorted list. */
export function groupPullRequests(prs, group) {
  const of = GROUPS[group]?.of;
  if (!of) return [["", prs]];
  const groups = new Map();
  for (const pr of prs) {
    const label = of(pr);
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label).push(pr);
  }
  return [...groups.entries()];
}

export function pullRequestTotals(prs) {
  const open = prs.filter((p) => p.state === "open");
  return {
    open: open.length,
    dependabot: open.filter((p) => p.dependency).length,
    failing: open.filter((p) => p.check_state === "failing").length,
    conflicts: open.filter((p) => p.mergeable === "conflicting").length,
    idle: open.filter((p) => (p.days_since_human_activity ?? Infinity) > 14)
      .length,
  };
}

export const PR_EXPORT_COLUMNS = [
  ["repository", "Repository"],
  ["number", "Number"],
  ["title", "Title"],
  ["state", "State"],
  ["author", "Author"],
  ["author_kind", "Author kind"],
  ["created_at", "Created"],
  ["last_human_activity_at", "Last activity by a person"],
  ["age_days", "Age (days)"],
  ["check_state", "Checks"],
  ["required_state", "Required checks"],
  ["mergeable", "Mergeable"],
  ["draft", "Draft"],
  ["ecosystem", "Ecosystem"],
  ["group", "Group"],
  ["update", "Update"],
  ["update_size", "Update size"],
  ["superseded_by", "Superseded by"],
  ["html_url", "URL"],
].map(([key, label]) => ({ key, label }));

export function pullRequestExportRows(prs) {
  return prs.map((pr) => ({
    repository: pr.repository,
    number: pr.number,
    title: pr.title,
    state: pr.state,
    author: pr.author,
    author_kind: authorKind(pr),
    created_at: pr.created_at,
    last_human_activity_at: pr.last_human_activity_at,
    age_days: pr.age_days,
    check_state: pr.check_state,
    required_state: pr.required_state,
    mergeable: pr.mergeable,
    draft: pr.draft,
    ecosystem: ecosystemOf(pr),
    group: pr.dependency?.group || "",
    update: updateSummary(pr),
    update_size: pr.dependency?.update_size || "",
    superseded_by: pr.superseded_by ?? "",
    html_url: pr.html_url,
  }));
}
