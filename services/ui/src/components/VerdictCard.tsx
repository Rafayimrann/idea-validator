import { useState } from "react";
import type {
  DimensionScore,
  EvidenceItem,
  GateResult,
  Objection,
  Verdict,
} from "../contracts";

const LABELS: Record<string, string> = {
  demand_pain: "Demand and pain",
  competition: "Competition",
  differentiation: "Differentiation",
  feasibility: "Feasibility for you",
  risk: "Risk",
  learning: "Learning and portfolio",
};

const VERDICT_TEXT: Record<string, string> = {
  GO: "GO",
  PIVOT: "PIVOT",
  "NO-GO": "NO-GO",
  INSUFFICIENT_EVIDENCE: "INSUFFICIENT EVIDENCE",
};

function verdictClass(v: string): string {
  return `verdict verdict-${v.toLowerCase().replace(/_/g, "-")}`;
}

function Gate({ name, gate }: { name: string; gate: GateResult }) {
  return (
    <li className={`gate gate-${gate.status}`}>
      <strong>{name}</strong>: {gate.status.replace("_", " ")}
      {gate.detail && <span className="muted"> — {gate.detail}</span>}
    </li>
  );
}

export interface CardActions {
  /** U8: re-check one dimension's claim. Returns the critic's outcome. */
  onChallenge?: (
    dimension: string,
  ) => Promise<{ outcome: string; reason: string }>;
  /** U7: apply one "what would make this GO" suggestion (creates the next version). */
  onApplyWhatif?: (index: number) => Promise<void>;
}

function ScoreRow({
  s,
  weight,
  penalty,
  evidence,
  onChallenge,
}: {
  s: DimensionScore;
  weight: number | undefined;
  penalty: number | undefined;
  evidence: Map<string, EvidenceItem>;
  onChallenge?: CardActions["onChallenge"];
}) {
  const [state, setState] = useState<{ busy: boolean; text?: string }>({
    busy: false,
  });
  async function challenge() {
    if (!onChallenge) return;
    setState({ busy: true });
    try {
      const r = await onChallenge(s.dimension);
      setState({
        busy: false,
        text:
          r.outcome === "removed"
            ? `Removed: ${r.reason}`
            : `Defended: ${r.reason}`,
      });
    } catch (err) {
      setState({
        busy: false,
        text: err instanceof Error ? err.message : String(err),
      });
    }
  }
  return (
    <tr>
      <th scope="row">{LABELS[s.dimension] ?? s.dimension}</th>
      <td>
        <span className="bar" aria-hidden="true">
          <span style={{ width: `${(s.score / 5) * 100}%` }} />
        </span>
        {s.score.toFixed(1)} / 5
        {penalty ? <span className="error small"> (−{penalty})</span> : null}
      </td>
      <td>{weight !== undefined ? `${Math.round(weight * 10) / 10}%` : "–"}</td>
      <td>{Math.round(s.confidence * 100)}%</td>
      <td>
        <p className="reason">{s.reason}</p>
        <ul className="evidence">
          {s.evidence_ids.map((id) => {
            const e = evidence.get(id);
            return (
              <li key={id}>
                {e ? (
                  <a
                    href={e.url}
                    target="_blank"
                    rel="noreferrer noopener"
                    title={e.quote}
                  >
                    {e.card_name || id}{" "}
                    <span className="muted">({e.source})</span>
                  </a>
                ) : (
                  <code>{id}</code>
                )}
              </li>
            );
          })}
        </ul>
        <span className="muted small">
          {s.rubric_version} · {s.model}
        </span>
        {onChallenge && (
          <div>
            <button
              className="link small"
              onClick={challenge}
              disabled={state.busy}
              aria-label={`Challenge ${LABELS[s.dimension] ?? s.dimension}`}
            >
              {state.busy ? "Checking…" : "Challenge"}
            </button>
            {state.text && (
              <span className="small" role="status">
                {" "}
                {state.text}
              </span>
            )}
          </div>
        )}
      </td>
    </tr>
  );
}

export function VerdictCard({
  verdict,
  evidence = [],
  objections = [],
  cacheHit = false,
  onChallenge,
  onApplyWhatif,
}: {
  verdict: Verdict;
  evidence?: EvidenceItem[];
  objections?: Objection[];
  cacheHit?: boolean;
} & CardActions) {
  const [applying, setApplying] = useState<number | null>(null);
  const penalties = (verdict.penalties ?? {}) as Record<string, number>;
  const byId = new Map(evidence.map((e) => [e.evidence_id, e]));
  const weights = verdict.weights as Record<string, number>;
  const borderline = verdict.stability === "BORDERLINE";
  return (
    <article className="card verdict-card" aria-label="Verdict">
      <header className="verdict-head">
        <span
          className={verdictClass(verdict.verdict)}
          data-testid="verdict-label"
        >
          {VERDICT_TEXT[verdict.verdict] ?? verdict.verdict}
        </span>
        {borderline && <span className="badge warn">BORDERLINE</span>}
        {!borderline && verdict.verdict !== "INSUFFICIENT_EVIDENCE" && (
          <span className="badge">STABLE</span>
        )}
        {cacheHit && (
          <span
            className="badge"
            title="Same idea, profile, rubrics, prompts and model as an earlier run"
          >
            from cache
          </span>
        )}
        <span className="stat">
          Score <strong>{verdict.score ?? "–"}</strong> / 100
        </span>
        <span className="stat">
          Confidence{" "}
          <strong>
            {verdict.confidence !== null
              ? `${Math.round(verdict.confidence * 100)}%`
              : "–"}
          </strong>
        </span>
      </header>

      {verdict.reasons && verdict.reasons.length > 0 && (
        <ul className="reasons">
          {verdict.reasons.map((r, i) => (
            <li key={i}>{r}</li>
          ))}
        </ul>
      )}

      {verdict.missing_dimensions && verdict.missing_dimensions.length > 0 && (
        <p className="error" role="note">
          Missing evidence for:{" "}
          {verdict.missing_dimensions.map((d) => LABELS[d] ?? d).join(", ")}.
          The system does not guess these.
        </p>
      )}

      <h3>Gates</h3>
      <ul className="gates" aria-label="Gates">
        <Gate name="Evidence" gate={verdict.gates.evidence} />
        <Gate name="Feasibility" gate={verdict.gates.feasibility} />
        <Gate name="Risk" gate={verdict.gates.risk} />
        <Gate name="Duplicate" gate={verdict.gates.duplicate} />
      </ul>

      {verdict.scores.length > 0 && (
        <>
          <h3>Six dimensions</h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Dimension</th>
                  <th scope="col">Score</th>
                  <th scope="col">Weight</th>
                  <th scope="col">Confidence</th>
                  <th scope="col">Why, and evidence</th>
                </tr>
              </thead>
              <tbody>
                {verdict.scores.map((s) => (
                  <ScoreRow
                    key={s.dimension}
                    s={s}
                    weight={weights[s.dimension]}
                    penalty={penalties[s.dimension]}
                    evidence={byId}
                    onChallenge={onChallenge}
                  />
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      <h3>Stability</h3>
      <p>
        {verdict.sensitivity.flipped} of {verdict.sensitivity.runs} sensitivity
        runs change the verdict
        {verdict.weakest_dimension && (
          <> · weakest dimension: {LABELS[verdict.weakest_dimension]}</>
        )}
      </p>
      {verdict.sensitivity.flips && verdict.sensitivity.flips.length > 0 && (
        <ul className="flips">
          {verdict.sensitivity.flips.map((f, i) => (
            <li key={i}>
              {f.perturbation} → {VERDICT_TEXT[f.verdict]}{" "}
              {f.score !== null && <span className="muted">({f.score})</span>}
            </li>
          ))}
        </ul>
      )}

      {verdict.what_would_make_go && verdict.what_would_make_go.length > 0 && (
        <>
          <h3>What would make this GO</h3>
          <ul className="whatif">
            {verdict.what_would_make_go.map((w, i) => (
              <li key={i}>
                {w.change} → {VERDICT_TEXT[w.new_verdict]}{" "}
                {w.new_stability === "STABLE" ? "(stable)" : "(borderline)"}
                {w.new_score !== null && (
                  <span className="muted"> · score {w.new_score}</span>
                )}
                {onApplyWhatif && (
                  <button
                    className="link small"
                    disabled={applying !== null}
                    onClick={async () => {
                      setApplying(i);
                      try {
                        await onApplyWhatif(i);
                      } finally {
                        setApplying(null);
                      }
                    }}
                  >
                    {applying === i
                      ? "Creating version…"
                      : "Apply → new version"}
                  </button>
                )}
              </li>
            ))}
          </ul>
        </>
      )}

      {objections.length > 0 && (
        <>
          <h3>Objections the critic accepted</h3>
          <ul className="objections">
            {objections.map((o) => (
              <li key={o.objection_id}>
                <strong>{LABELS[o.dimension] ?? o.dimension}</strong>: {o.text}{" "}
                {(o.evidence_ids ?? []).map((id) => {
                  const e = byId.get(id);
                  return e ? (
                    <a
                      key={id}
                      href={e.url}
                      target="_blank"
                      rel="noreferrer noopener"
                    >
                      [{e.card_name || id}]
                    </a>
                  ) : (
                    <code key={id}>{id}</code>
                  );
                })}
              </li>
            ))}
          </ul>
        </>
      )}

      <footer className="muted small">
        Thresholds: GO ≥ {verdict.thresholds.T_go}, NO-GO &lt;{" "}
        {verdict.thresholds.T_no}, floor {verdict.thresholds.floor} · engine{" "}
        {verdict.versions.engine} · rubrics {verdict.versions.rubrics || "–"} ·
        weights {verdict.versions.profile_weights}
      </footer>
    </article>
  );
}
