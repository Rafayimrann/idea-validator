import { useState } from "react";
import type { Approval } from "../contracts";

/** U4: the system states the cost and waits for a yes or no before going over budget. */
export function ApprovalDialog({
  approval,
  onDecide,
}: {
  approval: Approval;
  onDecide: (approve: boolean) => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function decide(approve: boolean) {
    setBusy(true);
    setError(null);
    try {
      await onDecide(approve);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <div className="modal-backdrop">
      <div
        className="card modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="approval-title"
      >
        <h3 id="approval-title">Approve this step?</h3>
        <p>{approval.description}</p>
        <p className="muted small">
          Estimated extra tokens: {approval.estimated_tokens.toLocaleString()} ·
          used so far: {approval.tokens_used.toLocaleString()} of{" "}
          {approval.budget_tokens.toLocaleString()}
        </p>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="row">
          <button onClick={() => decide(true)} disabled={busy}>
            Approve
          </button>
          <button
            className="secondary"
            onClick={() => decide(false)}
            disabled={busy}
          >
            Decline
          </button>
        </div>
      </div>
    </div>
  );
}
