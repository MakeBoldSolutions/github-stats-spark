// Helpers for the maintenance inbox (served by the admin API only; inbox data
// never goes into the public export).

export const DISPOSITION_LABELS = {
  merge_after_validation: "Merge after validation",
  update: "Update",
  consolidate: "Consolidate",
  close_superseded: "Close as superseded",
  close_obsolete: "Close as obsolete",
  defer: "Defer",
  investigate: "Investigate",
  strengthen_tests: "Strengthen tests",
};

const LEVEL_TONES = {
  1: "critical",
  2: "critical",
  3: "caution",
  4: "caution",
  5: "info",
  6: "neutral",
};

export const levelTone = (level) => LEVEL_TONES[level] || "neutral";

/** Findings for the repositories in scope; findings with no repository
 * (such as publication) always show. */
export function scopeFindings(findings, repositories) {
  if (!repositories) return findings;
  const names = new Set(repositories.map((name) => name.toLowerCase()));
  return findings.filter(
    (f) => !f.repository || names.has(f.repository.toLowerCase()),
  );
}

/** The commands to show: those of the current disposition, else those for
 * investigating. */
export function commandsFor(finding) {
  const chosen = finding.disposition?.disposition;
  if (chosen && finding.commands?.[chosen]) {
    return { disposition: chosen, lines: finding.commands[chosen] };
  }
  return {
    disposition: "investigate",
    lines: finding.commands?.investigate || [],
  };
}

/** Why a disposition form cannot be saved yet, or null. */
export function dispositionProblem({ disposition, note, review_on }, today) {
  if (!disposition) return "Choose a disposition.";
  if (disposition === "defer") {
    if (!note.trim()) return "A deferral needs a reason.";
    if (!review_on || review_on <= today)
      return "A deferral needs a review date in the future.";
  }
  return null;
}
