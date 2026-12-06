import { useEffect, useState } from "react";
import { api } from "../api";
import type { CompareResponse, IdeaDetail, IdeaSummary } from "../contracts";

const LABELS: Record<string, string> = {
  demand_pain: "Demand and pain",
  competition: "Competition",
  differentiation: "Differentiation",
  feasibility: "Feasibility",
  risk: "Risk",
  learning: "Learning",
  score: "Weighted score",
  confidence: "Confidence",
};

/** U6, U9: every idea with its versions and verdicts, and a side-by-side comparison of two ideas. */
export function HistoryPage({
  ideas,
  onOpenRun,
}: {
  ideas: IdeaSummary[];
  onOpenRun: (runId: string) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [detail, setDetail] = useState<IdeaDetail | null>(null);
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [cmp, setCmp] = useState<CompareResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setDetail(null);
    api
      .versions(open)
      .then(setDetail)
      .catch((err) => setError(String(err?.message ?? err)));
  }, [open]);

  async function compare() {
    setError(null);
    try {
      setCmp(await api.compare(a, b));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  if (ideas.length === 0)
    return <p className="muted">No ideas yet. Validate one or run Discover.</p>;

  return (
    <section aria-label="History">
      <div className="card">
        <h2>Your ideas</h2>
        <ul className="ideas">
          {ideas.map((i) => (
            <li key={i.idea_id}>
              <button
                className="link"
                onClick={() => setOpen(open === i.idea_id ? null : i.idea_id)}
              >
                {i.title}
              </button>{" "}
              <span className="muted small">
                · v{i.latest_version} · {i.source} ·{" "}
                {new Date(i.created_at).toLocaleDateString()}
              </span>
              {open === i.idea_id && detail && (
                <div className="table-wrap">
                  <table className="versions">
                    <thead>
                      <tr>
                        <th>Version</th>
                        <th>Verdict</th>
                        <th>Score</th>
                        <th>Confidence</th>
                        <th>Text</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {detail.versions.map((v) => (
                        <tr key={v.version}>
                          <td>v{v.version}</td>
                          <td>
                            {v.verdict ?? v.status ?? "—"}{" "}
                            {v.stability === "BORDERLINE" && (
                              <span className="muted">(borderline)</span>
                            )}
                          </td>
                          <td>{v.score ?? "—"}</td>
                          <td>{v.confidence ?? "—"}</td>
                          <td className="small">{v.text.slice(0, 120)}</td>
                          <td>
                            {v.run_id && (
                              <button
                                className="link"
                                onClick={() => onOpenRun(v.run_id as string)}
                              >
                                open
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </li>
          ))}
        </ul>
      </div>

      <div className="card">
        <h3>Compare two ideas</h3>
        <div className="row">
          <select
            aria-label="First idea"
            value={a}
            onChange={(e) => setA(e.target.value)}
          >
            <option value="">First idea…</option>
            {ideas.map((i) => (
              <option key={i.idea_id} value={i.idea_id}>
                {i.title}
              </option>
            ))}
          </select>
          <select
            aria-label="Second idea"
            value={b}
            onChange={(e) => setB(e.target.value)}
          >
            <option value="">Second idea…</option>
            {ideas.map((i) => (
              <option key={i.idea_id} value={i.idea_id}>
                {i.title}
              </option>
            ))}
          </select>
          <button onClick={compare} disabled={!a || !b || a === b}>
            Compare
          </button>
        </div>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {cmp && (
          <div className="table-wrap">
            <table className="compare">
              <thead>
                <tr>
                  <th />
                  <th>{cmp.a.title}</th>
                  <th>{cmp.b.title}</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th>Verdict</th>
                  <td>{cmp.a_verdict ?? "—"}</td>
                  <td>{cmp.b_verdict ?? "—"}</td>
                </tr>
                {cmp.rows.map((r) => (
                  <tr key={r.dimension}>
                    <th>{LABELS[r.dimension] ?? r.dimension}</th>
                    <td
                      className={
                        r.a !== null && r.b !== null && r.a > r.b
                          ? "better"
                          : ""
                      }
                    >
                      {r.a ?? "—"}
                    </td>
                    <td
                      className={
                        r.a !== null && r.b !== null && r.b > r.a
                          ? "better"
                          : ""
                      }
                    >
                      {r.b ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
