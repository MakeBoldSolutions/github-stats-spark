import PropTypes from "prop-types";
import FilterBar from "./FilterBar";
import styles from "./ScopeSelector.module.css";

/** Load a source's dashboard: a full navigation, so data and caches reset. */
function openSource(slug) {
  const url = new URL(window.location.href);
  url.searchParams.set("user", slug);
  window.location.assign(url.toString());
}

const KIND = { user: "user", org: "organization", repo: "repository" };

/**
 * The public site's source switcher: every user, organization and
 * repository the self-hosted stack publishes. Choosing one loads its
 * dashboard through `?user=<slug>`, the same link that can be shared.
 */
export default function SourcePicker({
  sources,
  current,
  onSelect = openSource,
}) {
  if (sources.length < 2) return null;
  const known = sources.some((s) => s.slug === current);
  const fields = [
    {
      id: "public-source",
      label: "Source",
      value: known ? current : "",
      allLabel: known ? null : "Choose a source",
      options: sources.map((s) => ({
        value: s.slug,
        label: `${s.identifier} (${KIND[s.type] || s.type})`,
      })),
      onChange: (slug) => slug && slug !== current && onSelect(slug),
    },
  ];
  return (
    <div className={styles.bar}>
      <div className="container">
        <FilterBar label="Dashboard source" fields={fields} />
      </div>
    </div>
  );
}

SourcePicker.propTypes = {
  sources: PropTypes.arrayOf(
    PropTypes.shape({
      slug: PropTypes.string.isRequired,
      identifier: PropTypes.string.isRequired,
      type: PropTypes.string,
    }),
  ).isRequired,
  current: PropTypes.string.isRequired,
  onSelect: PropTypes.func,
};
