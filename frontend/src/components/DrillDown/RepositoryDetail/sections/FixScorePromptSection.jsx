import { useMemo, useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import { Badge } from "@/components/Brand";
import {
  buildPrompt,
  getFixScoreBlockers,
  PROMPT_MODES,
} from "./fixScorePrompt";
import styles from "../../RepositoryDetail.module.css";

const SEVERITY_TONE = {
  high: "critical",
  medium: "caution",
  external: "info",
  low: "positive",
};

function FixScorePromptSection({ repository, expanded, onToggle }) {
  const [copied, setCopied] = useState(false);
  const [mode, setMode] = useState("review");
  const blockers = useMemo(() => getFixScoreBlockers(repository), [repository]);
  const prompt = useMemo(
    () => buildPrompt(repository, blockers, mode),
    [repository, blockers, mode],
  );

  const copyPrompt = async () => {
    if (!navigator.clipboard) return;
    await navigator.clipboard.writeText(prompt);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };

  return (
    <section className={styles.fixScorePanel}>
      <h3
        className={styles.fixScoreHeader}
        onClick={() => onToggle("remediation")}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            onToggle("remediation");
          }
        }}
        aria-expanded={expanded}
      >
        <span className={styles.fixScoreHeaderText}>
          <span>Fix score prompt</span>
        </span>
        {blockers.length > 0 ? (
          <Badge tone="caution">{blockers.length} signals</Badge>
        ) : (
          <Badge tone="positive">Ready</Badge>
        )}
        {expanded ? (
          <ChevronUp size={18} aria-hidden="true" />
        ) : (
          <ChevronDown size={18} aria-hidden="true" />
        )}
      </h3>

      {expanded && (
        <div className={styles.fixScoreBody}>
          <div className={styles.blockerList}>
            {blockers.length > 0 ? (
              blockers.map((blocker) => (
                <div
                  key={`${blocker.label}-${blocker.detail}`}
                  className={styles.blockerItem}
                >
                  <Badge tone={SEVERITY_TONE[blocker.severity] || "neutral"}>
                    {blocker.severity}
                  </Badge>
                  <div>
                    <div className={styles.blockerTitle}>{blocker.label}</div>
                    <div className={styles.fixScoreMuted}>{blocker.detail}</div>
                  </div>
                </div>
              ))
            ) : (
              <p className={styles.fixScoreMuted}>
                No dashboard-visible blockers. Run the prompt to inspect the
                latest audit files and verification gates.
              </p>
            )}
          </div>

          <fieldset className={styles.promptModes}>
            <legend>How far may the assistant go?</legend>
            {Object.entries(PROMPT_MODES).map(([value, { label, hint }]) => (
              <label key={value}>
                <input
                  type="radio"
                  name={`prompt-mode-${repository.name}`}
                  value={value}
                  checked={mode === value}
                  onChange={() => setMode(value)}
                />
                <span>
                  {label}
                  <span className={styles.fixScoreMuted}> {hint}</span>
                </span>
              </label>
            ))}
          </fieldset>

          <textarea
            className={styles.promptText}
            value={prompt}
            readOnly
            aria-label={`Fix score prompt for ${repository.name}`}
          />

          <button
            type="button"
            className={styles.copyPromptButton}
            onClick={copyPrompt}
          >
            {copied ? "Copied" : "Copy prompt"}
          </button>
        </div>
      )}
    </section>
  );
}

export default FixScorePromptSection;
