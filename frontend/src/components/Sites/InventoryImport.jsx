import { useState } from "react";
import PropTypes from "prop-types";
import { Button, Card } from "@/components/Brand";
import { adminApi } from "@/services/adminApi";
import styles from "./Infrastructure.module.css";

export default function InventoryImport({ onImported, onUnauthorized }) {
  const [file, setFile] = useState(null);
  const [inventory, setInventory] = useState(null);
  const [preview, setPreview] = useState(null);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  const inspect = async () => {
    setBusy(true);
    setMessage("");
    setPreview(null);
    try {
      if (!file || file.size > 1_000_000)
        throw new Error("Choose an inventory JSON file smaller than 1 MB.");
      const payload = JSON.parse(await file.text());
      await adminApi.session();
      const plan = await adminApi.previewInfrastructure(payload);
      setInventory(payload);
      setPreview(plan);
    } catch (error) {
      if (error.status === 401) onUnauthorized();
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  };

  const importFile = async () => {
    setBusy(true);
    try {
      await adminApi.session();
      const result = await adminApi.importInfrastructure(inventory, confirmed);
      await onImported();
      setMessage(
        result.already_imported
          ? "This snapshot is already imported; no duplicate records were created."
          : "Inventory imported. Existing edits and monitoring settings were retained.",
      );
      setPreview(null);
      setInventory(null);
      setConfirmed(false);
    } catch (error) {
      if (error.status === 401) onUnauthorized();
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card padding="md">
      <details>
        <summary className={styles.summary}>
          Import IIS and Cloudflare inventory
        </summary>
        <p>
          Upload a VM Stats Spark report or reviewed inventory JSON. Preview
          before importing. This adds private inventory records; monitoring and
          application links remain under your control.
        </p>
        <div className={styles.controls}>
          <label>
            Inventory JSON
            <input
              type="file"
              accept=".json,application/json"
              onChange={(event) => {
                setFile(event.target.files?.[0] || null);
                setPreview(null);
                setInventory(null);
                setConfirmed(false);
                setMessage("");
              }}
            />
          </label>
          <Button onClick={inspect} disabled={!file || busy}>
            Preview inventory
          </Button>
        </div>
        {preview && (
          <div>
            <p role="status">
              Observed {preview.observed_on}: {preview.new} new,{" "}
              {preview.updated} updated, {preview.unchanged} unchanged
              properties.
            </p>
            {preview.server && (
              <p>
                VM {preview.server.computer_name}; observed{" "}
                {preview.observed_at}. Transition observations:{" "}
                {preview.properties.reduce(
                  (n, row) => n + (row.transition_observations || 0),
                  0,
                )}
                .
              </p>
            )}
            <ul className={styles.preview}>
              {preview.properties.map((row) => (
                <li key={row.key}>
                  <strong>{row.name}</strong> — {row.action};{" "}
                  {row.relationship.confidence};{" "}
                  {row.relationship.candidates
                    .map(
                      (repo) =>
                        `${repo.name}${repo.is_private ? " (private)" : ""}`,
                    )
                    .join(", ") || "repository unknown"}
                </li>
              ))}
            </ul>
            <label className={styles.check}>
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(event) => setConfirmed(event.target.checked)}
              />
              Keep this snapshot and its repository references in my signed-in
              private inventory.
            </label>
            <Button onClick={importFile} disabled={!confirmed || busy}>
              Import {preview.properties.length} properties
            </Button>
          </div>
        )}
        {message && <p role="status">{message}</p>}
      </details>
    </Card>
  );
}

InventoryImport.propTypes = {
  onImported: PropTypes.func.isRequired,
  onUnauthorized: PropTypes.func.isRequired,
};
