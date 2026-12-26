import { useEffect, useState } from "react";
import PropTypes from "prop-types";
import { Button, Card } from "@/components/Brand";
import { applicationChoices } from "@/components/Admin/SitesPanel";
import { adminApi } from "@/services/adminApi";
import { monitorUrl, PROPERTY_STATUSES } from "@/utils/infrastructure";
import styles from "./Infrastructure.module.css";

export default function PropertyEditor({
  property,
  tree,
  onUpdated,
  onUnauthorized,
  onClose,
}) {
  const [form, setForm] = useState({});
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  useEffect(() => {
    setForm({
      name: property.name,
      repository_name: property.repository_name || "",
      status: property.status,
      next_action: property.next_action,
      replacement_url: property.replacement_url || "",
      application_id: property.application_id || "",
    });
    setUrl(monitorUrl(property));
  }, [property]);
  const set = (key) => (event) =>
    setForm((previous) => ({ ...previous, [key]: event.target.value }));
  const run = async (action, success) => {
    setBusy(true);
    setMessage("");
    try {
      await adminApi.session();
      const data = await action();
      if (data) await onUpdated(data);
      setMessage(success);
    } catch (error) {
      if (error.status === 401) onUnauthorized();
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  };
  const save = (event) => {
    event.preventDefault();
    run(
      () =>
        adminApi.editWebProperty(property.id, {
          ...form,
          application_id: form.application_id
            ? Number(form.application_id)
            : null,
          repository_name: form.repository_name || null,
          replacement_url: form.replacement_url || null,
        }),
      "Property saved. Imported observations are retained separately.",
    );
  };
  const monitor = () =>
    run(async () => {
      const key = (value) => {
        const parsed = new URL(value);
        return `${parsed.host}${parsed.pathname.replace(/\/$/, "")}`;
      };
      if (property.monitoring.some((env) => key(env.url) === key(url)))
        throw new Error(
          "This URL is already registered. Manage its checks under Admin, Sites.",
        );
      await adminApi.addEnvironment(property.application_id, {
        kind: "production",
        url,
      });
      return adminApi.infrastructure();
    }, "URL registered. The scheduled worker will check it; live availability remains unknown until a check completes.");
  const {
    iis,
    hostnames,
    runtime,
    server,
    deployment,
    repository_relationship: relationship,
  } = property.facts;

  return (
    <Card padding="md">
      <div className={styles.controls}>
        <h3>{property.name}</h3>
        <Button variant="ghost" onClick={onClose}>
          Close details
        </Button>
      </div>
      <p>
        Snapshot observed {property.observed_on}. IIS state and source targets
        describe the export; live checks describe public availability.
      </p>
      <dl className={styles.facts}>
        {server && (
          <>
            <dt>VM / observed</dt>
            <dd>
              {server.computer_name} ({server.key});{" "}
              {property.facts.observed_at}
            </dd>
          </>
        )}
        <dt>Confirmed source repository</dt>
        <dd>
          {property.repository_name ? (
            <a
              href={`https://github.com/${property.repository_name}`}
              target="_blank"
              rel="noopener noreferrer"
            >
              {property.repository_name}
            </a>
          ) : (
            "Needs mapping review"
          )}
        </dd>
        <dt>IIS site / pool</dt>
        <dd>
          {iis.site_name} / {iis.application_pool}
        </dd>
        <dt>Physical directory</dt>
        <dd>
          <code>{iis.physical_path}</code>
        </dd>
        <dt>State at export</dt>
        <dd>{iis.state_at_export}</dd>
        <dt>Bindings</dt>
        <dd>{iis.bindings.join("; ")}</dd>
        <dt>Source target / verified public runtime</dt>
        <dd>
          {runtime.source_target || "Unknown"} /{" "}
          {runtime.public_runtime || "Not verified"}
        </dd>
        <dt>Repository evidence</dt>
        <dd>
          {relationship.confidence}:{" "}
          {relationship.candidates
            .map(
              (r) => `${r.name}${r.is_private ? " (private reference)" : ""}`,
            )
            .join(", ") || "Unknown"}
          . Deployed commit not established by this mapping.
        </dd>
        <dt>Observed consolidation</dt>
        <dd>{PROPERTY_STATUSES[property.facts.consolidation.status]}</dd>
        {deployment && (
          <>
            <dt>Deployed assembly / version</dt>
            <dd>
              {deployment.assembly || "Not reported"} /{" "}
              {deployment.product_version || "Not reported"}; target{" "}
              {deployment.target_framework || "Not reported"}
            </dd>
            <dt>Reported commit</dt>
            <dd>
              <code>{deployment.commit_sha || "Not reported"}</code>. Assembly
              metadata does not verify source provenance.
            </dd>
            <dt>Assembly SHA-256</dt>
            <dd>
              <code>{deployment.assembly_sha256 || "Not reported"}</code>
            </dd>
          </>
        )}
        <dt>Recent transition observations</dt>
        <dd>
          {property.transition_history?.length ? (
            <ul>
              {property.transition_history.map((run, index) => (
                <li key={`${run.plan_id}-${index}`}>
                  <strong>{run.status}</strong> ({run.step});{" "}
                  {run.restore_test_status}; started {run.started_at};{" "}
                  {run.completed_at
                    ? `completed ${run.completed_at}`
                    : "completion not recorded"}
                  . Plan <code>{run.plan_id}</code>.{" "}
                  <code>{run.previous_path}</code> →{" "}
                  <code>{run.release_path}</code>.
                </li>
              ))}
            </ul>
          ) : (
            "No transition observations imported"
          )}
        </dd>
        <dt>Scheduled Cloudflare observations</dt>
        <dd>
          {hostnames.map((h) => (
            <div key={h.hostname}>
              <strong>{h.hostname}</strong>:{" "}
              {h.cloud_freshness?.status || "unknown"}
              {h.cloud_observation?.dns_records?.map((r, index) => (
                <div key={index}>
                  {r.type} to {r.content}; {r.proxied ? "proxied" : "DNS only"}
                </div>
              ))}
              {h.cloud_observation && (
                <details>
                  <summary>
                    Zone redirect rules (matching depends on hostname, path and
                    rule order)
                  </summary>
                  {h.cloud_observation.redirect_rules.map((r) => (
                    <div key={r.id}>
                      {r.description || r.id}:{" "}
                      {r.enabled === false ? "disabled" : "enabled"}
                      <pre>{r.expression}</pre>
                    </div>
                  ))}
                </details>
              )}
            </div>
          ))}
        </dd>
        <dt>Hostnames and DNS</dt>
        <dd>
          <ul>
            {hostnames.map((h) => (
              <li key={h.hostname}>
                <strong>{h.hostname}</strong>:{" "}
                {h.cloudflare
                  ? `${h.cloudflare.type} → ${h.cloudflare.target}; ${h.cloudflare.proxied ? "proxied" : "DNS only"}; observed ${h.cloudflare.observed_on}`
                  : h.dns_verification.replaceAll("-", " ")}
              </li>
            ))}
          </ul>
        </dd>
        <dt>Monitors</dt>
        <dd>
          {property.monitoring.length ? (
            <ul>
              {property.monitoring.map((env) => (
                <li key={env.id}>
                  {env.url} — {env.state}
                  {env.checked_at
                    ? `; checked ${env.checked_at}`
                    : "; not checked yet"}
                  {env.final_url ? `; final URL ${env.final_url}` : ""}
                </li>
              ))}
            </ul>
          ) : (
            "No registered monitor for these hostnames"
          )}
        </dd>
      </dl>
      <form onSubmit={save} className={styles.form}>
        <label>
          Property name
          <input
            required
            maxLength={120}
            value={form.name || ""}
            onChange={set("name")}
          />
        </label>
        <label>
          Confirmed repository
          <input
            placeholder="owner/repository"
            value={form.repository_name || ""}
            onChange={set("repository_name")}
          />
        </label>
        <label>
          Lifecycle
          <select value={form.status || "review"} onChange={set("status")}>
            {Object.entries(PROPERTY_STATUSES).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Managed application
          <select
            value={form.application_id || ""}
            onChange={set("application_id")}
          >
            <option value="">Unlinked</option>
            {applicationChoices(tree).map((choice) => (
              <option key={choice.value} value={choice.value}>
                {choice.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Replacement URL
          <input
            type="url"
            value={form.replacement_url || ""}
            onChange={set("replacement_url")}
          />
        </label>
        <label>
          Next action
          <textarea
            value={form.next_action || ""}
            maxLength={2000}
            onChange={set("next_action")}
          />
        </label>
        <div className={styles.controls}>
          <Button type="submit" disabled={busy}>
            Save property
          </Button>
          {!property.application_id && (
            <Button
              variant="secondary"
              disabled={busy}
              onClick={() =>
                run(
                  () => adminApi.createPropertyApplication(property.id),
                  "Managed application linked. You can now register a public URL for checks.",
                )
              }
            >
              Create application for this property
            </Button>
          )}
        </div>
      </form>
      <div className={styles.controls}>
        <label>
          URL to monitor
          <input
            type="url"
            value={url}
            onChange={(event) => setUrl(event.target.value)}
          />
        </label>
        <Button
          disabled={busy || !property.application_id || !url}
          onClick={monitor}
        >
          Start monitoring this URL
        </Button>
      </div>
      {!property.application_id && (
        <p>
          Link or create a managed application before registering a monitor.
          Review the protocol and hostname before starting checks.
        </p>
      )}
      {message && <p role="status">{message}</p>}
    </Card>
  );
}

PropertyEditor.propTypes = {
  property: PropTypes.object.isRequired,
  tree: PropTypes.array.isRequired,
  onUpdated: PropTypes.func.isRequired,
  onUnauthorized: PropTypes.func.isRequired,
  onClose: PropTypes.func.isRequired,
};
