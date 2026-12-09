import { useCallback, useMemo, useState } from "react";
import PropTypes from "prop-types";
import { Button } from "@/components/Brand";
import { adminApi } from "@/services/adminApi";
import useAdminResource from "@/hooks/useAdminResource";
import { KIND_LABELS, applicationPath } from "@/utils/sites";
import styles from "./Admin.module.css";

/** Active applications from the managed-lists tree, as picker options. */
export function applicationChoices(tree) {
  const choices = [];
  for (const client of tree || []) {
    if (client.retired) continue;
    for (const project of client.projects || []) {
      if (project.retired) continue;
      for (const application of project.applications || []) {
        if (application.retired) continue;
        choices.push({
          value: String(application.id),
          label: [
            client.id === null ? "Internal" : client.name,
            project.name,
            application.name,
          ].join(" / "),
        });
      }
    }
  }
  return choices.sort((a, b) => a.label.localeCompare(b.label));
}

const EMPTY_FORM = { application: "", kind: "production", url: "" };

/**
 * Register website environments on applications. Only public internet
 * addresses are accepted. Environments are paused or retired, never deleted,
 * so their history stays.
 */
export default function SitesPanel({ onUnauthorized, onEditLists }) {
  const loadEnvironments = useCallback(() => adminApi.environments(true), []);
  const loadTree = useCallback(() => adminApi.portfolio(), []);
  const environments = useAdminResource(loadEnvironments, onUnauthorized);
  const tree = useAdminResource(loadTree, onUnauthorized);
  const [form, setForm] = useState(EMPTY_FORM);
  const [message, setMessage] = useState({ kind: "", text: "" });
  const [busy, setBusy] = useState(false);

  const choices = useMemo(() => applicationChoices(tree.data), [tree.data]);
  const update = (field) => (event) =>
    setForm((previous) => ({ ...previous, [field]: event.target.value }));

  const run = async (action, success) => {
    setBusy(true);
    setMessage({ kind: "", text: "" });
    try {
      await action();
      setMessage({ kind: "ok", text: success });
      await environments.reload();
    } catch (error) {
      if (error.status === 401) onUnauthorized();
      setMessage({ kind: "error", text: error.message });
    } finally {
      setBusy(false);
    }
  };

  const add = (event) => {
    event.preventDefault();
    run(async () => {
      await adminApi.addEnvironment(Number(form.application), {
        kind: form.kind,
        url: form.url,
      });
      setForm((previous) => ({
        ...EMPTY_FORM,
        application: previous.application,
      }));
    }, `Added ${form.url}. The first check runs within a few minutes.`);
  };

  const rows = environments.data || [];

  return (
    <section className={styles.panel} aria-labelledby="sites-admin-heading">
      <h2 id="sites-admin-heading">Websites</h2>
      <p className={styles.muted}>
        Add the URL of each environment of an application. The worker checks it
        every few minutes from this server. Only public internet addresses are
        accepted; addresses on this network, the server itself and metadata
        services are refused, also when reached through a redirect.
      </p>
      <p className={styles.muted}>
        Each repository&apos;s GitHub homepage is added as a production site
        after every collection, with an application named after the repository
        when it has none. Those sites follow GitHub: a changed homepage moves
        the site and a cleared one retires it. Sites added here are never
        changed by that.
      </p>

      {!tree.loading && choices.length === 0 && (
        <p className={styles.notice} role="note">
          There are no applications yet.{" "}
          {onEditLists && (
            <Button size="sm" variant="ghost" onClick={onEditLists}>
              Add one under Lists
            </Button>
          )}
        </p>
      )}

      <form
        className={styles.form}
        onSubmit={add}
        aria-label="Add a website environment"
      >
        <div className={styles.field}>
          <label htmlFor="site-application">Application</label>
          <select
            id="site-application"
            className={styles.input}
            value={form.application}
            onChange={update("application")}
            required
          >
            <option value="">Choose an application</option>
            {choices.map((choice) => (
              <option key={choice.value} value={choice.value}>
                {choice.label}
              </option>
            ))}
          </select>
        </div>
        <div className={styles.field}>
          <label htmlFor="site-kind">Environment</label>
          <select
            id="site-kind"
            className={styles.input}
            value={form.kind}
            onChange={update("kind")}
          >
            {Object.entries(KIND_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
        <div className={styles.field}>
          <label htmlFor="site-url">URL</label>
          <input
            id="site-url"
            type="url"
            className={styles.input}
            placeholder="https://www.example.com/"
            value={form.url}
            onChange={update("url")}
            required
          />
        </div>
        <Button type="submit" disabled={busy}>
          {busy ? "Saving…" : "Add environment"}
        </Button>
      </form>

      <div role="status" aria-live="polite">
        {message.text && (
          <p
            className={`${styles.notice} ${message.kind === "error" ? styles.noticeError : ""}`}
          >
            {message.text}
          </p>
        )}
      </div>

      {!environments.loading && rows.length > 0 && (
        <div className={styles.tableWrap}>
          <table className={styles.table}>
            <caption>Registered environments</caption>
            <thead>
              <tr>
                <th scope="col">Application</th>
                <th scope="col">Environment</th>
                <th scope="col">URL</th>
                <th scope="col">Checks</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((env) => {
                const name = `${applicationPath(env)} ${KIND_LABELS[env.kind] || env.kind}`;
                const status = env.retired
                  ? "Retired"
                  : env.enabled
                    ? "On"
                    : "Paused";
                return (
                  <tr key={env.id}>
                    <td>{applicationPath(env)}</td>
                    <td>{KIND_LABELS[env.kind] || env.kind}</td>
                    <td>
                      {env.url}
                      {env.origin_repository && (
                        <span className={styles.muted}>
                          {" "}
                          From the GitHub homepage of {env.origin_repository}
                        </span>
                      )}
                    </td>
                    <td>{status}</td>
                    <td>
                      <div className={styles.actions}>
                        {!env.retired && (
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={busy}
                            aria-label={`${env.enabled ? "Pause" : "Resume"} checks for ${name}`}
                            onClick={() =>
                              run(
                                () =>
                                  adminApi.editEnvironment(env.id, {
                                    enabled: !env.enabled,
                                  }),
                                `${env.enabled ? "Paused" : "Resumed"} checks for ${env.url}.`,
                              )
                            }
                          >
                            {env.enabled ? "Pause" : "Resume"}
                          </Button>
                        )}
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={busy}
                          aria-label={`${env.retired ? "Restore" : "Retire"} ${name}`}
                          onClick={() =>
                            run(
                              () =>
                                adminApi.editEnvironment(env.id, {
                                  retired: !env.retired,
                                }),
                              env.retired
                                ? `Restored ${env.url}.`
                                : `Retired ${env.url}. Its history is kept.`,
                            )
                          }
                        >
                          {env.retired ? "Restore" : "Retire"}
                        </Button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

SitesPanel.propTypes = {
  onUnauthorized: PropTypes.func.isRequired,
  onEditLists: PropTypes.func,
};
