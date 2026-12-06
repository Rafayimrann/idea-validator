import { useState, type FormEvent } from "react";
import type { ValidateRequest } from "../contracts";

export function IdeaForm({
  onSubmit,
  disabled,
}: {
  onSubmit: (b: ValidateRequest) => Promise<void>;
  disabled?: boolean;
}) {
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onSubmit({ title, text });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card" onSubmit={submit} aria-label="Validate an idea">
      <h2>Validate an idea</h2>
      <label>
        Title
        <input
          required
          minLength={3}
          maxLength={200}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
      </label>
      <label>
        Describe it: who is it for, what problem does it solve, what would you
        build?
        <textarea
          required
          minLength={10}
          maxLength={5000}
          rows={5}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="submit" disabled={busy || disabled}>
        {busy ? "Starting…" : "Get a verdict"}
      </button>
    </form>
  );
}
