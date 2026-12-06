import { useCallback, useEffect, useRef, useState } from "react";
import { api, streamEvents } from "../api";
import type { Run, RunEvent } from "../contracts";
import { AgentPanel } from "./AgentPanel";
import { ApprovalDialog } from "./ApprovalDialog";
import { DiscoverResults } from "./DiscoverResults";
import { QuestionForm } from "./QuestionForm";
import { VerdictCard } from "./VerdictCard";

const VALIDATE_STEPS: Record<string, string> = {
  intake: "Reading your idea and profile",
  clarify: "Questions that change the result",
  cache_check: "Cached verdict?",
  retrieve: "Hybrid search for evidence",
  deep_search: "Live search if evidence is thin",
  niche: "Niche and trend",
  score: "Four scorers in parallel",
  challenge: "Skeptic and critic",
  verdict: "Verdict engine",
  save: "Saving",
};
const DISCOVER_STEPS: Record<string, string> = {
  intake: "Reading your wish and profile",
  niches: "Niches and gaps",
  debate: "Ideator vs Skeptic, judged by the Critic",
  approve: "Budget check",
  validate_ideas: "Validating survivors",
  rank: "Ranking",
};
const TERMINAL = new Set(["SUCCEEDED", "FAILED"]);
const POLL_MS = 2000;

/** U3: live run view. Events arrive over SSE; the run itself is re-read whenever something changes.
 *  If EventSource is unavailable or the stream drops, it falls back to polling. */
export function RunView({
  runId,
  onOpenRun,
}: {
  runId: string;
  onOpenRun?: (runId: string) => void;
}) {
  const [run, setRun] = useState<Run | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const lastSeq = useRef(0);

  const refresh = useCallback(async () => {
    try {
      setRun(await api.getRun(runId));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [runId]);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    lastSeq.current = 0;
    setEvents([]);
    setRun(null);
    setError(null);

    const push = (e: RunEvent) => {
      if (e.seq <= lastSeq.current) return;
      lastSeq.current = e.seq;
      setEvents((prev) => [...prev, e]);
    };

    async function poll() {
      try {
        const [r, ev] = await Promise.all([
          api.getRun(runId),
          api.getEvents(runId, lastSeq.current),
        ]);
        if (stopped) return;
        setRun(r);
        ev.forEach(push);
        if (!TERMINAL.has(r.status)) timer = setTimeout(poll, POLL_MS);
      } catch (err) {
        if (!stopped)
          setError(err instanceof Error ? err.message : String(err));
      }
    }

    let close = () => undefined as void;
    if (typeof EventSource === "undefined") {
      poll();
    } else {
      refresh();
      close = streamEvents(
        runId,
        (e) => {
          push(e);
          if (e.type !== "budget") refresh();
        },
        () => {
          if (!stopped) poll(); // stream ended (finished, paused or dropped): one more read settles it
        },
      );
    }
    return () => {
      stopped = true;
      close();
      if (timer) clearTimeout(timer);
    };
  }, [runId, refresh]);

  if (error)
    return (
      <p className="error" role="alert">
        {error}
      </p>
    );
  if (!run) return <p className="muted">Loading run…</p>;

  const steps = run.kind === "discover" ? DISCOVER_STEPS : VALIDATE_STEPS;
  const done = new Set(run.steps_done ?? []);
  const failed = events.find((e) => e.type === "error");
  const pending = run.pending;
  const ideaId = run.idea_id;
  const version = run.version;

  return (
    <section aria-label="Run">
      <div className="card">
        <h2>
          {run.kind === "discover" ? "Discover" : "Validate"} run{" "}
          <code>{run.run_id.slice(0, 8)}</code>{" "}
          <span className={`badge status-${run.status.toLowerCase()}`}>
            {run.status.replace(/_/g, " ")}
          </span>
        </h2>
        <ol className="steps">
          {Object.entries(steps).map(([step, label]) => {
            const state = done.has(step)
              ? (run.cached_steps ?? []).includes(step)
                ? "cached"
                : "done"
              : failed?.step === step
                ? "failed"
                : run.current_step === step
                  ? TERMINAL.has(run.status)
                    ? "pending"
                    : "running"
                  : "pending";
            return (
              <li key={step} className={`step step-${state}`}>
                {label} <span className="muted">· {state}</span>
              </li>
            );
          })}
        </ol>
        {run.error && <p className="error">{run.error}</p>}
      </div>

      <AgentPanel
        events={events}
        budget={run.budget}
        cost={run.cost_usd ?? 0}
        cachedSteps={run.cached_steps}
      />

      {run.status === "WAITING_FOR_ANSWER" && pending?.kind === "question" && (
        <QuestionForm
          questions={pending.questions ?? []}
          onSubmit={async (answers) => {
            await api.answer(run.run_id, answers);
            await refresh();
          }}
        />
      )}
      {run.status === "WAITING_FOR_APPROVAL" && pending?.approval && (
        <ApprovalDialog
          approval={pending.approval}
          onDecide={async (approve) => {
            await api.approve(run.run_id, approve);
            await refresh();
          }}
        />
      )}

      {run.verdict && (
        <VerdictCard
          verdict={run.verdict}
          evidence={run.evidence}
          objections={run.objections}
          cacheHit={run.cache_hit}
          onChallenge={
            ideaId && version
              ? async (dimension) => {
                  const r = await api.challenge(ideaId, version, dimension);
                  await refresh();
                  return r.result;
                }
              : undefined
          }
          onApplyWhatif={
            ideaId && version && onOpenRun
              ? async (index) => {
                  const r = await api.whatif(ideaId, version, index);
                  onOpenRun(r.run_id);
                }
              : undefined
          }
        />
      )}

      {run.discover && <DiscoverResults result={run.discover} />}
    </section>
  );
}
