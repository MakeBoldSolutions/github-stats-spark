import { useCallback, useEffect, useMemo, useState } from "react";
import PropTypes from "prop-types";
import { Badge, Button, Card } from "@/components/Brand";
import { adminApi } from "@/services/adminApi";
import {
  DISPOSITION_LABELS,
  commandsFor,
  dispositionProblem,
  levelTone,
  scopeFindings,
} from "@/utils/inbox";
import styles from "./InboxView.module.css";

const today = () => new Date().toISOString().slice(0, 10);

function Commands({ finding }) {
  const { disposition, lines } = commandsFor(finding);
  const [copied, setCopied] = useState(false);
  if (!lines.length) return null;
  const copy = async () => {
    if (!navigator.clipboard) return;
    await navigator.clipboard.writeText(lines.join("\n"));
    setCopied(true);
  };
  return (
    <div className={styles.commands}>
      <div className={styles.commandsHeader}>
        <span className={styles.muted}>
          Commands for {DISPOSITION_LABELS[disposition].toLowerCase()} (not run
          for you)
        </span>
        <Button variant="ghost" size="sm" onClick={copy}>
          {copied ? "Copied" : "Copy"}
        </Button>
      </div>
      <pre className={styles.code}>{lines.join("\n")}</pre>
    </div>
  );
}

function DispositionForm({ finding, onSaved, onToast }) {
  const [form, setForm] = useState({
    disposition: "",
    note: "",
    review_on: "",
  });
  const [saving, setSaving] = useState(false);
  const problem = dispositionProblem(form, today());
  const set = (key) => (event) =>
    setForm((previous) => ({ ...previous, [key]: event.target.value }));

  const save = async (event) => {
    event.preventDefault();
    if (problem) return;
    setSaving(true);
    try {
      await adminApi.session(); // supplies the CSRF token for the request
      await adminApi.recordDisposition({
        finding_key: finding.key,
        disposition: form.disposition,
        note: form.note,
        review_on: form.review_on || null,
      });
      onToast?.("Disposition recorded", "success");
      onSaved();
    } catch (error) {
      onToast?.(`Could not record it: ${error.message}`, "error");
    } finally {
      setSaving(false);
    }
  };

  const id = (name) => `${finding.key}-${name}`;
  return (
    <form className={styles.form} onSubmit={save}>
      <label htmlFor={id("disposition")}>Disposition</label>
      <select
        id={id("disposition")}
        value={form.disposition}
        onChange={set("disposition")}
      >
        <option value="">Choose…</option>
        {finding.dispositions.map((value) => (
          <option key={value} value={value}>
            {DISPOSITION_LABELS[value] || value}
          </option>
        ))}
      </select>
      <label htmlFor={id("note")}>Note</label>
      <textarea
        id={id("note")}
        rows={2}
        maxLength={500}
        value={form.note}
        onChange={set("note")}
      />
      <label htmlFor={id("review")}>Review on</label>
      <input
        id={id("review")}
        type="date"
        value={form.review_on}
        onChange={set("review_on")}
      />
      {problem && form.disposition && (
        <p className={styles.problem} role="alert">
          {problem}
        </p>
      )}
      <Button type="submit" size="sm" disabled={Boolean(problem) || saving}>
        {saving ? "Saving…" : "Record"}
      </Button>
    </form>
  );
}

function Finding({ finding, onSaved, onToast }) {
  const [deciding, setDeciding] = useState(false);
  const current = finding.disposition;
  return (
    <article
      className={`${styles.finding} ${finding.deferred ? styles.deferred : ""}`}
      aria-label={finding.title}
    >
      <header className={styles.findingHeader}>
        <Badge tone={levelTone(finding.level)}>{finding.level_label}</Badge>
        {finding.core && <Badge tone="brand">Core</Badge>}
        {finding.deferred && (
          <Badge tone="neutral">Deferred until {current.review_on}</Badge>
        )}
        {finding.review_due && <Badge tone="caution">Review due</Badge>}
        <strong className={styles.title}>{finding.title}</strong>
        {finding.repository && (
          <a
            href={finding.repository_url}
            target="_blank"
            rel="noopener noreferrer"
            className={styles.muted}
          >
            {finding.repository}
          </a>
        )}
      </header>
      <ul className={styles.reasons}>
        {finding.reasons.map((reason) => (
          <li key={reason}>{reason}</li>
        ))}
      </ul>
      <p className={styles.recommendation}>{finding.recommendation}</p>
      <p className={styles.muted}>
        Policy: {finding.policy} Validation: {finding.validation}
      </p>
      {finding.links?.length > 0 && (
        <p className={styles.links}>
          {finding.links.map((link) => (
            <a
              key={link.url}
              href={link.url}
              target="_blank"
              rel="noopener noreferrer"
            >
              {link.label}
            </a>
          ))}
        </p>
      )}
      {current && (
        <p className={styles.decision}>
          {DISPOSITION_LABELS[current.disposition]} by {current.decided_by} on{" "}
          {current.decided_at.slice(0, 10)}
          {current.note && `: ${current.note}`}
        </p>
      )}
      <Commands finding={finding} />
      {deciding ? (
        <DispositionForm
          finding={finding}
          onToast={onToast}
          onSaved={() => {
            setDeciding(false);
            onSaved();
          }}
        />
      ) : (
        <Button variant="secondary" size="sm" onClick={() => setDeciding(true)}>
          {current ? "Change decision" : "Decide"}
        </Button>
      )}
    </article>
  );
}

/**
 * The maintenance inbox: what needs a decision across the repositories in
 * scope, highest priority first, with the evidence, a recommendation, the
 * exact commands to carry it out and a recorded disposition. Read from the
 * admin API; nothing here is public.
 */
function InboxView({ repositories, onToast }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    try {
      setData(await adminApi.inbox());
      setError(null);
    } catch (failure) {
      setError(
        failure.status === 401
          ? "Sign in under Admin to see the maintenance inbox."
          : `The maintenance inbox could not be read: ${failure.message}`,
      );
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const findings = useMemo(
    () => (data ? scopeFindings(data.findings, repositories) : []),
    [data, repositories],
  );
  const resolved = useMemo(
    () => (data ? scopeFindings(data.resolved, repositories) : []),
    [data, repositories],
  );

  return (
    <Card padding="none">
      <div className={styles.header}>
        <h3 id="inbox-heading">Maintenance inbox</h3>
        {data && (
          <span className={styles.muted}>
            {findings.length} active,{" "}
            {findings.filter((f) => !f.disposition).length} without a decision,{" "}
            {findings.filter((f) => f.deferred).length} deferred
          </span>
        )}
      </div>
      <div className={styles.body} aria-labelledby="inbox-heading">
        {error && <p className={styles.muted}>{error}</p>}
        {!error && !data && <p className={styles.muted}>Loading the inbox…</p>}
        {data && findings.length === 0 && (
          <p className={styles.muted}>Nothing needs a decision.</p>
        )}
        {findings.map((finding) => (
          <Finding
            key={finding.key}
            finding={finding}
            onSaved={load}
            onToast={onToast}
          />
        ))}
        {resolved.length > 0 && (
          <details>
            <summary className={styles.muted}>
              {resolved.length} resolved in the last 14 days
            </summary>
            <ul className={styles.reasons}>
              {resolved.map((finding) => (
                <li key={finding.key}>
                  {finding.title}
                  {finding.repository && ` (${finding.repository})`}, resolved{" "}
                  {finding.resolved_at.slice(0, 10)}
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </Card>
  );
}

const findingShape = PropTypes.shape({
  key: PropTypes.string.isRequired,
  title: PropTypes.string,
  level: PropTypes.number,
  dispositions: PropTypes.arrayOf(PropTypes.string),
});

Finding.propTypes = {
  finding: findingShape.isRequired,
  onSaved: PropTypes.func.isRequired,
  onToast: PropTypes.func,
};
DispositionForm.propTypes = Finding.propTypes;
Commands.propTypes = { finding: findingShape.isRequired };
InboxView.propTypes = {
  repositories: PropTypes.arrayOf(PropTypes.string),
  onToast: PropTypes.func,
};

export default InboxView;
