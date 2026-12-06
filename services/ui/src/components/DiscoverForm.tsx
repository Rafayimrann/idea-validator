import { useState, type FormEvent } from "react";
import type { DiscoverRequest } from "../contracts";

/** U2: "suggest projects for me", optionally steered by a wish. */
export function DiscoverForm({
  disabled,
  onSubmit,
}: {
  disabled?: boolean;
  onSubmit: (b: DiscoverRequest) => Promise<void>;
}) {
  const [wish, setWish] = useState("");
  const [n, setN] = useState(3);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onSubmit({ wish: wish.trim(), n });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card" onSubmit={submit} aria-label="Discover ideas">
      <h2>Discover ideas for you</h2>
      <p className="muted small">
        The Ideator proposes ideas in real niches with gaps, the Skeptic attacks
        them with evidence, the Critic judges, and the survivors get a full
        verdict. You approve before it spends more than your budget allows.
      </p>
      <label>
        Wish (optional)
        <input
          value={wish}
          maxLength={300}
          onChange={(e) => setWish(e.target.value)}
          placeholder="e.g. developer tools, education, health"
        />
      </label>
      <label>
        How many ideas
        <input
          type="number"
          min={1}
          max={5}
          value={n}
          onChange={(e) => setN(Number(e.target.value))}
        />
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="submit" disabled={disabled || busy}>
        {busy ? "Starting…" : "Discover"}
      </button>
    </form>
  );
}
