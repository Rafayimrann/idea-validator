import type { DiscoverResult } from "../contracts";

/** U2 output: ranked surviving ideas, each with its own verdict, and how the debate went. */
export function DiscoverResults({ result }: { result: DiscoverResult }) {
  return (
    <section className="card" aria-label="Discover results">
      <h3>Ideas that survived</h3>
      {result.ideas.length === 0 && (
        <p className="muted">No idea survived the skeptic. Try a wider wish.</p>
      )}
      <ol className="ranked">
        {result.ideas.map((i) => (
          <li key={i.idea_id}>
            <strong>{i.title}</strong>{" "}
            <span
              className={`badge verdict-${i.verdict.toLowerCase().replace(/_/g, "-")}`}
            >
              {i.verdict}
            </span>
            {i.score !== null && (
              <span className="muted"> · score {i.score}</span>
            )}
            {i.niche && <span className="muted"> · niche: {i.niche}</span>}
            <p>{i.text}</p>
            <p className="muted small">{i.reason}</p>
          </li>
        ))}
      </ol>
      {result.rounds.length > 0 && (
        <details>
          <summary>Debate rounds ({result.rounds.length})</summary>
          {result.rounds.map((r) => (
            <div key={r.round} className="small">
              <h4>Round {r.round}</h4>
              <p>Proposed: {r.proposed.join("; ")}</p>
              <p>Survived: {(r.survived ?? []).join("; ") || "none"}</p>
              {Object.entries(r.defeated ?? {}).map(([title, objections]) => (
                <p key={title} className="muted">
                  Defeated <em>{title}</em>: {objections.join(" · ")}
                </p>
              ))}
            </div>
          ))}
        </details>
      )}
    </section>
  );
}
