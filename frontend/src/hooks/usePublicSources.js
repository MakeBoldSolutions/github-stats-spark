import { useEffect, useState } from "react";

const sourcesUrl = () => {
  const base = import.meta.env.DEV ? "/" : import.meta.env.BASE_URL || "/";
  return `${base.endsWith("/") ? base : `${base}/`}data/sources.json`;
};

/**
 * The public source index (data/sources.json) the self-hosted worker
 * publishes with each GitHub Pages export: one entry per enabled user,
 * organization or repository, each with its dashboard slug. Only read on
 * the public site (`enabled` is false when a portfolio.json exists);
 * missing or invalid index means no switcher, never an error.
 */
export default function usePublicSources(enabled) {
  const [sources, setSources] = useState([]);

  useEffect(() => {
    if (!enabled) {
      setSources([]);
      return undefined;
    }
    let active = true;
    fetch(sourcesUrl(), { cache: "no-store" })
      .then((response) => (response.ok ? response.json() : null))
      .then((payload) => {
        if (!active) return;
        const list = Array.isArray(payload?.sources) ? payload.sources : [];
        setSources(
          list.filter(
            (s) =>
              typeof s?.slug === "string" && typeof s?.identifier === "string",
          ),
        );
      })
      .catch(() => active && setSources([]));
    return () => {
      active = false;
    };
  }, [enabled]);

  return sources;
}
