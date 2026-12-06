import type { Budget, RunEvent } from "../contracts";

const STEP_LABELS: Record<string, string> = {
  intake: "Reading the input",
  clarify: "Checking for questions that matter",
  cache_check: "Looking for a cached verdict",
  retrieve: "Searching the knowledge base",
  deep_search: "Live search for more evidence",
  niche: "Matching a niche and its trend",
  score: "Four scorers, in parallel",
  challenge: "Skeptic objects, critic checks",
  verdict: "Verdict engine",
  save: "Saving",
  niches: "Finding niches and gaps",
  debate: "Ideator, Gap Analyst, Skeptic, Critic",
  approve: "Checking the budget",
  validate_ideas: "Validating the surviving ideas",
  rank: "Ranking",
};

function describe(e: RunEvent): string {
  const d = e.data ?? {};
  switch (e.type) {
    case "step_started":
      return `${STEP_LABELS[e.step ?? ""] ?? e.step}…`;
    case "step_finished":
      return `${STEP_LABELS[e.step ?? ""] ?? e.step}: done`;
    case "agent": {
      const parts = Object.entries(d)
        .filter(([k]) => k !== "agent")
        .map(
          ([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : String(v)}`,
        );
      return `${d.agent ?? e.agent}: ${parts.join(" · ")}`;
    }
    case "cache_hit":
      return `cache hit (${d.what ?? "step"})`;
    case "question":
      return "waiting for your answer";
    case "approval":
      return "waiting for your approval";
    case "budget":
      return `tokens used: ${d.tokens_used} of ${d.budget_tokens}`;
    case "error":
      return `error: ${d.error}`;
    case "status":
      return `status: ${d.status}`;
    default:
      return e.type;
  }
}

/** U3: the running agent, its tool calls and its spend, as they happen. */
export function AgentPanel({
  events,
  budget,
  cost,
  cachedSteps,
}: {
  events: RunEvent[];
  budget?: Budget | null;
  cost: number;
  cachedSteps?: string[];
}) {
  const used = budget?.tokens_used ?? 0;
  const total = budget?.budget_tokens ?? 0;
  const pct = total ? Math.min(100, Math.round((used / total) * 100)) : 0;
  const shown = events
    .filter((e) => e.type !== "status" || e.data?.status !== "RUNNING")
    .slice(-40);
  return (
    <section className="card" aria-label="Agents at work">
      <h3>Agents at work</h3>
      <div className="row small">
        <span>
          Tokens: <strong>{used.toLocaleString()}</strong> /{" "}
          {total.toLocaleString()}
        </span>
        <span className="bar wide" aria-label={`budget ${pct}% used`}>
          <span style={{ width: `${pct}%` }} />
        </span>
        <span>
          Spend: <strong>${cost.toFixed(4)}</strong>
        </span>
        {cachedSteps && cachedSteps.length > 0 && (
          <span className="badge">cached: {cachedSteps.join(", ")}</span>
        )}
      </div>
      <ol className="events" aria-live="polite">
        {shown.map((e) => (
          <li key={e.seq} className={`event event-${e.type}`}>
            <span className="muted small">
              {new Date(e.ts).toLocaleTimeString()}
            </span>{" "}
            {describe(e)}
          </li>
        ))}
      </ol>
    </section>
  );
}
