export const PROPERTY_STATUSES = {
  active: "Active",
  review: "Needs review",
  retired: "Retired",
  "active-consolidated-demo": "Active consolidated demo",
  "outside-current-consolidation": "Separate product",
  "redirect-pending": "Redirect pending",
  "redirect-live-origin-retirement-pending":
    "Redirected; origin retirement pending",
  "package-migration-pending": "Package migration pending",
  "archive-ready": "Archive ready",
};

export function filterProperties(properties, search, status) {
  const query = search.trim().toLowerCase();
  return properties.filter((property) => {
    const {
      iis,
      hostnames,
      repository_relationship: relationship,
    } = property.facts;
    const text = [
      property.name,
      property.repository_name,
      property.next_action,
      iis.site_name,
      iis.physical_path,
      iis.application_pool,
      ...hostnames.map((h) => h.hostname),
      ...relationship.candidates.map((r) => r.name),
    ]
      .join(" ")
      .toLowerCase();
    return (
      (!status || property.status === status) &&
      (!query || text.includes(query))
    );
  });
}

export function monitorUrl(property) {
  const hostname = property.facts.hostnames[0]?.hostname;
  if (!hostname) return "";
  const https = property.facts.iis.bindings.some(
    (binding) =>
      binding.startsWith("https ") && binding.endsWith(`:${hostname}`),
  );
  return `${https ? "https" : "http"}://${hostname}/`;
}
