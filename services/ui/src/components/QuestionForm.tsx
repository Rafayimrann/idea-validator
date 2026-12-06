import { useState, type FormEvent } from "react";
import type { Question } from "../contracts";

/** U5: only questions whose answer changes the result are asked; each says why. */
export function QuestionForm({
  questions,
  onSubmit,
}: {
  questions: Question[];
  onSubmit: (
    answers: { question_id: string; value: string }[],
  ) => Promise<void>;
}) {
  const [choice, setChoice] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const complete = questions.every((q) => choice[q.question_id]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onSubmit(
        questions.map((q) => ({
          question_id: q.question_id,
          value: choice[q.question_id],
        })),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      className="card question"
      onSubmit={submit}
      aria-label="Clarifying questions"
    >
      <h3>One thing first</h3>
      {questions.map((q) => (
        <fieldset key={q.question_id}>
          <legend>{q.text}</legend>
          <p className="muted small">{q.reason}</p>
          {q.options.map((o) => (
            <label key={o.value} className="option">
              <input
                type="radio"
                name={q.question_id}
                value={o.value}
                checked={choice[q.question_id] === o.value}
                onChange={() =>
                  setChoice({ ...choice, [q.question_id]: o.value })
                }
              />
              {o.label}{" "}
              <span className="muted small">
                (about {Math.round(o.estimated_hours)} h,{" "}
                {o.feasibility_pass ? "fits" : "does not fit"} your hours)
              </span>
            </label>
          ))}
        </fieldset>
      ))}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="submit" disabled={!complete || busy}>
        {busy ? "Sending…" : "Continue"}
      </button>
    </form>
  );
}
