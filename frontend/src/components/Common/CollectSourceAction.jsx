import { useState } from "react";
import PropTypes from "prop-types";
import { Button } from "@/components/Brand";
import { adminApi } from "@/services/adminApi";

/**
 * "Collect now" for the source the dashboard is scoped to. Self-hosted only;
 * the request needs an admin session, and the API refuses it while another
 * collection runs or waits.
 */
export default function CollectSourceAction({ source, onToast }) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");

  const collect = async () => {
    setBusy(true);
    setNote("");
    try {
      await adminApi.session(); // supplies the CSRF token for the request
      await adminApi.collectSource(source.id);
      setNote(
        `Collecting ${source.identifier}. This dashboard updates when it finishes; reload in a few minutes.`,
      );
      onToast?.(`Collecting ${source.identifier}`, "info");
    } catch (error) {
      setNote(
        error.status === 401
          ? "Sign in under Admin to collect this source."
          : error.message,
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mb-md">
      <Button
        size="sm"
        variant="secondary"
        disabled={busy}
        aria-label={`Collect ${source.identifier} now`}
        onClick={collect}
      >
        {busy ? "Requesting…" : "Collect now"}
      </Button>
      <div role="status" aria-live="polite">
        {note && <p className="text-sm text-muted">{note}</p>}
      </div>
    </div>
  );
}

CollectSourceAction.propTypes = {
  source: PropTypes.shape({
    id: PropTypes.number.isRequired,
    identifier: PropTypes.string.isRequired,
  }).isRequired,
  onToast: PropTypes.func,
};
