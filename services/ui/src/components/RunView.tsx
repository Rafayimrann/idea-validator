import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Run, RunEvent } from "../contracts";
import { VerdictCard } from "./VerdictCard";

const STEP_NAMES: Record<string, string> = {
  intake: "Reading your idea and profile",
  retrieve: "Searching the knowledge base for evidence",
  score: "Scoring six dimensions",
  verdict: "Verdict engine: gates, score, stability",
  save: "Saving the verdict",
};
const POLL_MS = 1500;

/** Phase 1: polls the run and its events. Phase 2 replaces polling with an SSE stream. */
export function RunView({ runId }: { runId: string }) {
  const [run, setRun] = useState<Run | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const lastSeq = useRef(0);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    lastSeq.current = 0;
    setEvents([]);
    setRun(null);

    async function tick() {
      try {
        const [r, ev] = await Promise.all([api.getRun(runId), api.getEvents(runId, lastSeq.current)]);
        if (stopped) return;
        setRun(r);
        if (ev.length) {
          lastSeq.current = ev[ev.length - 1].seq;
          setEvents((prev) => [...prev, ...ev]);
        }
        if (r.status !== "SUCCEEDED" && r.status !== "FAILED") timer = setTimeout(tick, POLL_MS);
      } catch (err) {
        if (!stopped) setError(err instanceof Error ? err.message : String(err));
      }
    }
    tick();
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
    };
  }, [runId]);

  if (error) return <p className="error" role="alert">{error}</p>;
  if (!run) return <p className="muted">Loading run…</p>;

  const finished = new Set(events.filter((e) => e.type === "step_finished").map((e) => e.step));
  const failed = events.find((e) => e.type === "error");

  return (
    <section aria-label="Run">
      <div className="card">
        <h2>
          Run <code>{run.run_id}</code> <span className={`badge status-${run.status.toLowerCase()}`}>{run.status}</span>
        </h2>
        <ol className="steps">
          {Object.entries(STEP_NAMES).map(([step, label]) => {
            const state = finished.has(step)
              ? "done"
              : failed?.step === step
                ? "failed"
                : run.current_step === step
                  ? "running"
                  : "pending";
            return (
              <li key={step} className={`step step-${state}`}>
                {label} <span className="muted">· {state}</span>
              </li>
            );
          })}
        </ol>
        <p className="muted small">Spend so far: ${(run.cost_usd ?? 0).toFixed(4)}</p>
        {run.error && <p className="error">{run.error}</p>}
      </div>
      {run.verdict && <VerdictCard verdict={run.verdict} evidence={run.evidence} />}
    </section>
  );
}
