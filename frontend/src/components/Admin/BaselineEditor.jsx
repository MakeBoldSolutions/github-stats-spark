import { useState } from "react";
import PropTypes from "prop-types";
import { Button } from "@/components/Brand";
import styles from "./Admin.module.css";

export const KIND_LABELS = {
  library: "Library",
  api: "API",
  web_application: "Web application",
  static_site: "Static site",
  cli_tool: "Command-line tool",
  game: "Game",
  educational_example: "Educational example",
  other: "Other",
};

/** "job name: test, build" per line <-> { "job name": ["build", "test"] }. */
export function formatJobKinds(jobKinds = {}) {
  return Object.entries(jobKinds)
    .map(([name, kinds]) => `${name}: ${kinds.join(", ")}`)
    .join("\n");
}

export function parseJobKinds(text) {
  const out = {};
  for (const line of text.split("\n")) {
    const at = line.lastIndexOf(":");
    if (at < 1) continue;
    const name = line.slice(0, at).trim();
    const kinds = line
      .slice(at + 1)
      .split(",")
      .map((k) => k.trim().toLowerCase())
      .filter(Boolean);
    if (name && kinds.length) out[name] = kinds;
  }
  return out;
}

/**
 * What a repository is for and how it is expected to be validated. Declared
 * job kinds override the name rules (for example "validate: build, test").
 */
export default function BaselineEditor({
  repo,
  baseline,
  jobKinds,
  onSave,
  onCancel,
}) {
  const [kind, setKind] = useState(baseline?.kind || "");
  const [coreFunction, setCoreFunction] = useState(
    baseline?.core_function || "",
  );
  const [approach, setApproach] = useState(baseline?.validation_approach || "");
  const [notApplicable, setNotApplicable] = useState(
    Boolean(baseline?.not_applicable),
  );
  const [jobs, setJobs] = useState(formatJobKinds(baseline?.job_kinds));
  const id = (field) => `baseline-${field}-${repo}`;

  const submit = (event) => {
    event.preventDefault();
    onSave({
      full_name: repo,
      kind: kind || null,
      core_function: coreFunction,
      validation_approach: approach,
      not_applicable: notApplicable,
      job_kinds: parseJobKinds(jobs),
    });
  };

  return (
    <form
      className={styles.form}
      onSubmit={submit}
      aria-label={`Baseline for ${repo}`}
    >
      <div className={styles.field}>
        <label htmlFor={id("kind")}>Kind</label>
        <select
          id={id("kind")}
          className={styles.input}
          value={kind}
          onChange={(event) => setKind(event.target.value)}
        >
          <option value="">Not set</option>
          {Object.entries(KIND_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </div>
      <div className={styles.field}>
        <label htmlFor={id("core")}>Core function</label>
        <textarea
          id={id("core")}
          className={styles.input}
          maxLength={500}
          rows={2}
          value={coreFunction}
          onChange={(event) => setCoreFunction(event.target.value)}
        />
      </div>
      <div className={styles.field}>
        <label htmlFor={id("approach")}>Validation approach</label>
        <textarea
          id={id("approach")}
          className={styles.input}
          maxLength={500}
          rows={2}
          value={approach}
          onChange={(event) => setApproach(event.target.value)}
        />
      </div>
      <label className={styles.muted}>
        <input
          type="checkbox"
          checked={notApplicable}
          onChange={() => setNotApplicable(!notApplicable)}
        />{" "}
        Validation not applicable
      </label>
      <div className={styles.field}>
        <label htmlFor={id("jobs")}>Declared job kinds</label>
        <textarea
          id={id("jobs")}
          className={styles.input}
          rows={3}
          placeholder="validate: build, test"
          value={jobs}
          onChange={(event) => setJobs(event.target.value)}
        />
        <span className={styles.muted}>
          One job or workflow per line: name, a colon, then kinds from{" "}
          {jobKinds.join(", ")}. A declared name wins over the name rules.
        </span>
      </div>
      <div>
        <Button size="sm" type="submit">
          Save baseline
        </Button>{" "}
        <Button size="sm" variant="ghost" type="button" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

BaselineEditor.propTypes = {
  repo: PropTypes.string.isRequired,
  baseline: PropTypes.object,
  jobKinds: PropTypes.arrayOf(PropTypes.string).isRequired,
  onSave: PropTypes.func.isRequired,
  onCancel: PropTypes.func.isRequired,
};
