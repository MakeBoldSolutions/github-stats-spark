import PropTypes from "prop-types";
import { Badge, Button } from "@/components/Brand";
import {
  KIND_LABELS,
  STATE_LABELS,
  STATE_TONE,
  failureText,
  formatPercent,
} from "@/utils/sites";
import { shortUrl } from "@/components/Sites/siteColumns";
import styles from "../../RepositoryDetail.module.css";
import CollapsibleSection from "../CollapsibleSection";

/**
 * The websites monitored for this repository (self-hosted deployment only):
 * state, uptime and a way to open them in the Sites section.
 */
function MonitoredSitesSection({ sites, expanded, onToggle, onOpenSites }) {
  if (!sites?.length) return null;

  return (
    <CollapsibleSection
      section="sites"
      title="Monitored websites"
      expanded={expanded}
      onToggle={onToggle}
    >
      <div className={styles.sectionContent}>
        <ul className={styles.siteList}>
          {sites.map((env) => (
            <li key={env.id} className={styles.siteItem}>
              <Badge tone={STATE_TONE[env.state] || "neutral"}>
                {STATE_LABELS[env.state] || env.state}
              </Badge>{" "}
              <a href={env.url} target="_blank" rel="noopener noreferrer">
                {shortUrl(env.url)}
              </a>{" "}
              <span className={styles.textMuted}>
                {KIND_LABELS[env.kind] || env.kind} · uptime 24h{" "}
                {formatPercent(env.uptime?.["24h"]?.percent)}, 30d{" "}
                {formatPercent(env.uptime?.["30d"]?.percent)}
              </span>
              {env.state === "down" && (
                <div className={styles.textMuted}>
                  {failureText(env.last_check)}
                </div>
              )}
            </li>
          ))}
        </ul>
        {onOpenSites && (
          <Button size="sm" variant="secondary" onClick={onOpenSites}>
            Open in Sites
          </Button>
        )}
      </div>
    </CollapsibleSection>
  );
}

MonitoredSitesSection.propTypes = {
  sites: PropTypes.arrayOf(
    PropTypes.shape({
      id: PropTypes.number.isRequired,
      url: PropTypes.string.isRequired,
      state: PropTypes.string,
      kind: PropTypes.string,
    }),
  ),
  expanded: PropTypes.bool,
  onToggle: PropTypes.func.isRequired,
  onOpenSites: PropTypes.func,
};

export default MonitoredSitesSection;
