import PropTypes from "prop-types";
import { Badge, Button } from "@/components/Brand";
import {
  KIND_LABELS,
  STATE_LABELS,
  STATE_TONE,
  TLS_LABELS,
  TLS_TONE,
  applicationPath,
  failureText,
  formatMs,
  formatPercent,
} from "@/utils/sites";
import styles from "./SitesView.module.css";

export const formatDateTime = (value) =>
  value ? value.slice(0, 16).replace("T", " ") : "—";

export const shortUrl = (url) =>
  url.replace(/^https?:\/\//, "").replace(/\/$/, "");

/** The site's repositories; each opens its details when `onOpen` is given. */
export function RepositoryLinks({ names, onOpen }) {
  if (!names?.length) return <span className={styles.muted}>None linked</span>;
  return (
    <span className={styles.stateCell}>
      {names.map((name) =>
        onOpen ? (
          <button
            key={name}
            type="button"
            className={styles.repoLink}
            onClick={() => onOpen(name)}
            aria-label={`Open ${name} details`}
          >
            {name}
          </button>
        ) : (
          <span key={name}>{name}</span>
        ),
      )}
    </span>
  );
}

RepositoryLinks.propTypes = {
  names: PropTypes.arrayOf(PropTypes.string),
  onOpen: PropTypes.func,
};

/**
 * Table columns for the environments list. With `onCheck`, a down site offers
 * "Check now"; `checking` holds the ids whose check is running.
 * `onOpenRepository` makes each repository name open its details.
 */
export const environmentColumns = ({
  onCheck,
  checking = new Set(),
  onOpenRepository,
} = {}) => [
  {
    key: "application",
    header: "Application",
    render: (env) => (
      <>
        <span className={styles.strong}>{env.application}</span>
        <span className={styles.muted}>
          {" "}
          {[env.client || "Internal", env.project].filter(Boolean).join(" / ")}
        </span>
      </>
    ),
  },
  {
    key: "repositories",
    header: "Repositories",
    render: (env) => (
      <RepositoryLinks names={env.repositories} onOpen={onOpenRepository} />
    ),
  },
  {
    key: "kind",
    header: "Environment",
    render: (env) => KIND_LABELS[env.kind] || env.kind,
  },
  {
    key: "url",
    header: "URL",
    render: (env) => (
      <a
        href={env.url}
        target="_blank"
        rel="noopener noreferrer"
        className={styles.url}
      >
        {shortUrl(env.url)}
      </a>
    ),
  },
  {
    key: "state",
    header: "State",
    render: (env) => (
      <span className={styles.stateCell}>
        <Badge tone={STATE_TONE[env.state] || "neutral"}>
          {STATE_LABELS[env.state] || env.state}
        </Badge>
        {env.state === "down" && (
          <span className={styles.detail}>{failureText(env.last_check)}</span>
        )}
        {env.open_incident && (
          <span className={styles.detail}>
            Since {formatDateTime(env.open_incident.started_at)} UTC
          </span>
        )}
        {onCheck && env.state === "down" && (
          <Button
            size="sm"
            variant="secondary"
            disabled={checking.has(env.id)}
            aria-label={`Check ${shortUrl(env.url)} now`}
            onClick={() => onCheck(env)}
          >
            {checking.has(env.id) ? "Checking…" : "Check now"}
          </Button>
        )}
      </span>
    ),
  },
  {
    key: "response",
    header: "Response",
    render: (env) =>
      env.last_check
        ? `${env.last_check.status_code ?? "—"} · ${formatMs(env.last_check.response_ms)}`
        : "—",
  },
  {
    key: "uptime",
    header: "Uptime 24h / 7d / 30d",
    render: (env) =>
      ["24h", "7d", "30d"]
        .map((window) => formatPercent(env.uptime?.[window]?.percent))
        .join(" / "),
  },
  {
    key: "tls",
    header: "Certificate",
    render: (env) =>
      env.tls ? (
        <span className={styles.stateCell}>
          <Badge tone={TLS_TONE[env.tls.level] || "neutral"}>
            {TLS_LABELS[env.tls.level] || env.tls.level}
          </Badge>
          {env.tls.expires_at && (
            <span className={styles.detail}>
              {env.tls.expires_at.slice(0, 10)}
              {env.tls.days_left !== null && ` (${env.tls.days_left} days)`}
            </span>
          )}
        </span>
      ) : (
        <span className={styles.muted}>No TLS</span>
      ),
  },
  {
    key: "checked",
    header: "Last checked (UTC)",
    render: (env) => formatDateTime(env.last_check?.checked_at),
  },
];

export const incidentColumns = [
  {
    key: "application",
    header: "Site",
    render: (incident) =>
      `${applicationPath(incident.environment)} · ${
        KIND_LABELS[incident.environment.kind] || incident.environment.kind
      }`,
  },
  {
    key: "started",
    header: "Started (UTC)",
    render: (incident) => formatDateTime(incident.started_at),
  },
  {
    key: "ended",
    header: "Ended (UTC)",
    render: (incident) =>
      incident.ended_at ? (
        formatDateTime(incident.ended_at)
      ) : (
        <Badge tone="critical">Ongoing</Badge>
      ),
  },
  {
    key: "failure",
    header: "Failure",
    render: (incident) =>
      failureText({
        up: false,
        failure: incident.failure,
        detail: incident.detail,
      }),
  },
  { key: "failed_checks", header: "Failed checks" },
];

export const incidentKey = (incident) =>
  `${incident.environment.id}-${incident.started_at}`;
