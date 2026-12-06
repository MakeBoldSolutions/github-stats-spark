import { Badge } from "@/components/Brand";
import {
  CHECK_LABELS,
  CHECK_TONE,
  READ_LABELS,
  REASON_LABELS,
  REQUIRED_LABELS,
  STATE_LABELS,
  ecosystemLabel,
  ecosystemOf,
  updateSummary,
} from "@/utils/pullRequests";
import styles from "./MaintenanceView.module.css";

const day = (value) => (value ? value.slice(0, 10) : "—");
const days = (value) =>
  value === null || value === undefined ? "never" : `${value}d ago`;

const CONCLUSION_TONE = {
  success: "positive",
  failure: "critical",
  cancelled: "caution",
  timed_out: "critical",
  startup_failure: "critical",
};

/** Columns for the pull request list. */
export const pullRequestColumns = [
  {
    key: "title",
    header: "Pull request",
    render: (pr) => (
      <>
        <a
          href={pr.html_url}
          target="_blank"
          rel="noopener noreferrer"
          className={styles.strong}
        >
          {pr.repository}#{pr.number}
        </a>{" "}
        {pr.draft && <Badge tone="neutral">Draft</Badge>}
        <span className={styles.title}>{pr.title}</span>
        {pr.superseded_by && (
          <span className={styles.muted}>
            Superseded by #{pr.superseded_by}
          </span>
        )}
      </>
    ),
  },
  {
    key: "author",
    header: "Author",
    render: (pr) => (
      <>
        {pr.author || "unknown"}
        <span className={styles.muted}>
          {pr.author_is_bot ? "bot" : "person"}
        </span>
      </>
    ),
  },
  {
    key: "update",
    header: "Update",
    render: (pr) =>
      pr.dependency ? (
        <>
          {updateSummary(pr) || "—"}
          <span className={styles.muted}>
            {[ecosystemLabel(ecosystemOf(pr)), pr.dependency.update_size]
              .filter(Boolean)
              .join(" · ")}
          </span>
        </>
      ) : (
        <span className={styles.muted}>Not a dependency update</span>
      ),
  },
  {
    key: "checks",
    header: "Checks",
    render: (pr) => (
      <>
        <Badge tone={CHECK_TONE[pr.check_state] || "neutral"}>
          {CHECK_LABELS[pr.check_state] || pr.check_state}
        </Badge>
        <span className={styles.muted}>
          {REQUIRED_LABELS[pr.required_state] || pr.required_state}
        </span>
      </>
    ),
  },
  {
    key: "mergeable",
    header: "Merge",
    render: (pr) =>
      pr.state !== "open" ? (
        STATE_LABELS[pr.state] || pr.state
      ) : pr.mergeable === "conflicting" ? (
        <Badge tone="critical">Conflicts</Badge>
      ) : (
        <span>
          {pr.mergeable === "mergeable" ? "Mergeable" : "Not known yet"}
          {pr.auto_merge && <span className={styles.muted}>auto-merge on</span>}
        </span>
      ),
  },
  {
    key: "age",
    header: "Age",
    render: (pr) => (
      <>
        {pr.age_days ?? "—"}d
        <span className={styles.muted}>opened {day(pr.created_at)}</span>
      </>
    ),
  },
  {
    key: "activity",
    header: "Person's activity",
    render: (pr) => days(pr.days_since_human_activity),
  },
];

/** Columns for the per-repository evidence list. */
export const repositoryColumns = [
  {
    key: "full_name",
    header: "Repository",
    render: (repo) => (
      <a
        href={repo.html_url}
        target="_blank"
        rel="noopener noreferrer"
        className={styles.strong}
      >
        {repo.full_name}
      </a>
    ),
  },
  {
    key: "status",
    header: "Read",
    render: (repo) => (
      <>
        <Badge tone={repo.status === "available" ? "positive" : "caution"}>
          {READ_LABELS[repo.status] || repo.status}
        </Badge>
        {repo.status !== "available" && repo.reason !== "none" && (
          <span className={styles.muted}>
            {REASON_LABELS[repo.reason] || repo.reason}
            {repo.last_success_at && `; last read ${day(repo.last_success_at)}`}
          </span>
        )}
      </>
    ),
  },
  {
    key: "required",
    header: "Required checks",
    render: (repo) =>
      repo.required_checks?.length ? (
        repo.required_checks.join(", ")
      ) : (
        <span className={styles.muted}>None found</span>
      ),
  },
  {
    key: "workflows",
    header: `Default branch workflows`,
    render: (repo) =>
      repo.workflows?.length ? (
        <span className={styles.badges}>
          {repo.workflows.map((w) => (
            <a
              key={w.workflow}
              href={w.html_url}
              target="_blank"
              rel="noopener noreferrer"
              title={`${w.workflow}: ${w.conclusion || w.status} on ${(w.sha || "").slice(0, 7)}, ${day(w.run_at)}`}
            >
              <Badge tone={CONCLUSION_TONE[w.conclusion] || "neutral"}>
                {w.workflow}
              </Badge>
            </a>
          ))}
        </span>
      ) : (
        <span className={styles.muted}>
          {repo.workflows_status === "none" ? "No workflow runs" : "Not read"}
        </span>
      ),
  },
  {
    key: "release",
    header: "Latest release",
    render: (repo) =>
      repo.release ? (
        <a
          href={repo.release.html_url}
          target="_blank"
          rel="noopener noreferrer"
        >
          {repo.release.tag}
          <span className={styles.muted}>{day(repo.release.published_at)}</span>
        </a>
      ) : (
        <span className={styles.muted}>None</span>
      ),
  },
];
