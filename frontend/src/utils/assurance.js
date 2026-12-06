// Helpers for functional assurance in the Maintenance section: the worker's
// assessment of whether each repository's tests actually run
// (data/maintenance/assurance.json, self-hosted only).

import { repoKey } from "@/utils/scope";

export function isAssurancePayload(file) {
  return file?.schema_version === 1 && Array.isArray(file.repositories);
}

/** Keep only the repositories in scope. */
export function scopeAssuranceFile(file, keys) {
  if (!file || !keys) return file;
  return {
    ...file,
    repositories: file.repositories.filter((r) =>
      keys.has(repoKey(r.full_name)),
    ),
  };
}

export const STATE_LABELS = {
  passed: "Passed",
  failed: "Failed",
  missing: "Missing",
  unverified: "Unverified",
  unavailable: "Unavailable",
  unauthorized: "Unauthorized",
  unsupported: "Unsupported",
  stale: "Stale",
  not_applicable: "Not applicable",
};
export const STATE_TONE = {
  passed: "positive",
  failed: "critical",
  missing: "critical",
  stale: "caution",
  unverified: "caution",
  unsupported: "caution",
  unavailable: "neutral",
  unauthorized: "neutral",
  not_applicable: "neutral",
};
export const GATE_LABELS = {
  met: "Build and test required",
  gap: "Gap",
  not_applicable: "No automatic merging",
  unverified: "Not read yet",
};
export const GATE_TONE = {
  met: "positive",
  gap: "critical",
  not_applicable: "neutral",
  unverified: "caution",
};
export const SIDES = {
  tests_pull_requests: "Tests on pull requests",
  tests_default_branch: "Tests on the default branch",
  build_default_branch: "Build on the default branch",
};

/** Filter on any side's state and on the auto-merge gate. */
export function filterAssurance(rows, { side = "", state = "", gate = "" }) {
  return rows.filter((row) => {
    if (gate && row.auto_merge?.state !== gate) return false;
    if (!state) return true;
    const sides = side
      ? [side]
      : ["tests_pull_requests", "tests_default_branch"];
    return sides.some((key) => row[key]?.state === state);
  });
}

export function assuranceTotals(rows) {
  const count = (test) => rows.filter(test).length;
  return {
    repositories: rows.length,
    prTestsPassed: count((r) => r.tests_pull_requests?.state === "passed"),
    defaultTestsPassed: count(
      (r) => r.tests_default_branch?.state === "passed",
    ),
    noTests: count(
      (r) =>
        r.tests_pull_requests?.state === "missing" &&
        r.tests_default_branch?.state === "missing",
    ),
    gateGaps: count((r) => r.auto_merge?.state === "gap"),
    baselines: count(
      (r) => r.baseline?.core_function || r.baseline?.not_applicable,
    ),
  };
}

export const ASSURANCE_EXPORT_COLUMNS = [
  ["repository", "Repository"],
  ["kind", "Kind"],
  ["core_function", "Core function"],
  ["pr_tests", "Tests on pull requests"],
  ["pr_detail", "Pull request detail"],
  ["default_tests", "Tests on the default branch"],
  ["default_detail", "Default branch detail"],
  ["default_age_days", "Test result age (days)"],
  ["build", "Build on the default branch"],
  ["gate", "Auto-merge gate"],
  ["gate_missing", "Missing from required checks"],
  ["required_checks", "Required checks"],
];

export function assuranceExportRows(rows) {
  return rows.map((row) => ({
    repository: row.full_name,
    kind: row.baseline?.kind || "",
    core_function: row.baseline?.core_function || "",
    pr_tests: row.tests_pull_requests?.state,
    pr_detail: row.tests_pull_requests?.detail || "",
    default_tests: row.tests_default_branch?.state,
    default_detail: row.tests_default_branch?.detail || "",
    default_age_days: row.tests_default_branch?.age_days ?? "",
    build: row.build_default_branch?.state,
    gate: row.auto_merge?.state,
    gate_missing: (row.auto_merge?.missing || []).join(", "),
    required_checks: (row.auto_merge?.required || [])
      .map((r) => r.name)
      .join(", "),
  }));
}
