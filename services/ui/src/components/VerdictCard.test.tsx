import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import type { EvidenceItem, Verdict } from "../contracts";
import { VerdictCard } from "./VerdictCard";

const dims = [
  "demand_pain",
  "competition",
  "differentiation",
  "feasibility",
  "risk",
  "learning",
] as const;
const scores = [3.5, 2.0, 3.0, 4.0, 3.5, 4.5];

export function makeVerdict(over: Partial<Verdict> = {}): Verdict {
  return {
    idea_id: "idea_1",
    version: 1,
    run_id: "run_1",
    verdict: "GO",
    stability: "BORDERLINE",
    score: 70.5,
    confidence: 0.86,
    gates: {
      evidence: { status: "pass", detail: "5 sources on 2 platforms" },
      feasibility: {
        status: "pass",
        detail: "needs about 100 h of 240 h available",
      },
      risk: { status: "pass", detail: "" },
      duplicate: { status: "pass", detail: "" },
    },
    weights: {
      demand_pain: 15,
      competition: 15,
      differentiation: 15,
      feasibility: 25,
      risk: 10,
      learning: 20,
    },
    thresholds: { T_go: 70, T_no: 50, floor: 1.5 },
    scores: dims.map((d, i) => ({
      dimension: d,
      score: scores[i],
      confidence: 0.8,
      evidence_ids: ["card_abc123#c0"],
      reason: `reason for ${d}`,
      rubric_version: `${d}@v1`,
      model: "heuristic@v1",
    })),
    missing_dimensions: [],
    weakest_dimension: "competition",
    reasons: ["Score 70.50 >= T_go 70 and no dimension below the floor."],
    what_would_make_go: [
      {
        change: "Raise competition from 2 to 3",
        changes: [{ kind: "score", dimension: "competition", new_value: 3 }],
        new_score: 73.5,
        new_verdict: "GO",
        new_stability: "STABLE",
      },
    ],
    sensitivity: {
      runs: 14,
      flipped: 1,
      flips: [
        {
          perturbation: "weight feasibility -20%",
          verdict: "PIVOT",
          score: 69.87,
        },
      ],
    },
    versions: {
      engine: "m11@v1",
      rubrics: "r1",
      profile_weights: "w1:portfolio",
      prompts: "",
    },
    ...over,
  };
}

const evidence: EvidenceItem[] = [
  {
    evidence_id: "card_abc123#c0",
    card_id: "card_abc123",
    card_name: "Budgetly",
    quote: "students overspend",
    source: "hackernews",
    url: "https://news.ycombinator.com/item?id=1",
    retrieved_at: "2026-11-01T00:00:00Z",
  },
];

describe("VerdictCard", () => {
  it("shows the verdict, stability, score and confidence", () => {
    render(<VerdictCard verdict={makeVerdict()} evidence={evidence} />);
    expect(screen.getByTestId("verdict-label")).toHaveTextContent("GO");
    expect(screen.getByText("BORDERLINE")).toBeInTheDocument();
    expect(screen.getByText("70.5")).toBeInTheDocument();
    expect(screen.getByText("86%")).toBeInTheDocument();
  });

  it("lists all four gates and six scored dimensions with weights", () => {
    render(<VerdictCard verdict={makeVerdict()} evidence={evidence} />);
    const gates = within(
      screen.getByRole("list", { name: "Gates" }),
    ).getAllByRole("listitem");
    expect(gates.map((g) => g.textContent?.split(":")[0])).toEqual([
      "Evidence",
      "Feasibility",
      "Risk",
      "Duplicate",
    ]);
    const rows = screen.getAllByRole("row");
    expect(rows).toHaveLength(7); // header + six dimensions
    expect(screen.getByText("25%")).toBeInTheDocument(); // feasibility weight
  });

  it("links every evidence id to its source", () => {
    render(<VerdictCard verdict={makeVerdict()} evidence={evidence} />);
    const links = screen.getAllByRole("link", { name: /Budgetly/ });
    expect(links).toHaveLength(6);
    expect(links[0]).toHaveAttribute(
      "href",
      "https://news.ycombinator.com/item?id=1",
    );
    expect(links[0]).toHaveAttribute(
      "rel",
      expect.stringContaining("noopener"),
    );
  });

  it("shows what flips a borderline verdict and what would make it GO", () => {
    render(<VerdictCard verdict={makeVerdict()} evidence={evidence} />);
    expect(screen.getByText(/weight feasibility -20%/)).toBeInTheDocument();
    expect(
      screen.getByText(/Raise competition from 2 to 3/),
    ).toBeInTheDocument();
  });

  it("explains INSUFFICIENT EVIDENCE without inventing scores", () => {
    const v = makeVerdict({
      verdict: "INSUFFICIENT_EVIDENCE",
      stability: "STABLE",
      score: null,
      confidence: null,
      scores: [],
      gates: {
        evidence: {
          status: "fail",
          detail: "found 1 independent sources on 1 platforms",
        },
        feasibility: { status: "not_checked", detail: "" },
        risk: { status: "not_checked", detail: "" },
        duplicate: { status: "not_checked", detail: "" },
      },
      reasons: [
        "Evidence gate failed: found 1 independent sources on 1 platforms.",
      ],
      what_would_make_go: [],
      sensitivity: { runs: 14, flipped: 0, flips: [] },
    });
    render(<VerdictCard verdict={v} />);
    expect(screen.getByTestId("verdict-label")).toHaveTextContent(
      "INSUFFICIENT EVIDENCE",
    );
    expect(screen.getByText(/Evidence gate failed/)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.queryByText("STABLE")).not.toBeInTheDocument();
  });

  it("names missing dimensions", () => {
    render(
      <VerdictCard
        verdict={makeVerdict({
          verdict: "INSUFFICIENT_EVIDENCE",
          missing_dimensions: ["risk"],
        })}
      />,
    );
    expect(screen.getByRole("note")).toHaveTextContent(
      "Missing evidence for: Risk",
    );
  });
});

describe("VerdictCard actions (U7, U8)", () => {
  it("challenges a score and shows the critic's answer", async () => {
    const onChallenge = vi
      .fn()
      .mockResolvedValue({
        outcome: "removed",
        reason: "evidence did not support it",
      });
    render(<VerdictCard verdict={makeVerdict()} onChallenge={onChallenge} />);
    const buttons = screen.getAllByRole("button", { name: /challenge/i });
    expect(buttons).toHaveLength(6);
    await userEvent.click(buttons[1]);
    expect(onChallenge).toHaveBeenCalledWith("competition");
    expect(
      await screen.findByText(/evidence did not support it/),
    ).toBeInTheDocument();
  });

  it("applies a what-if suggestion", async () => {
    const onApply = vi.fn().mockResolvedValue(undefined);
    render(<VerdictCard verdict={makeVerdict()} onApplyWhatif={onApply} />);
    await userEvent.click(screen.getByRole("button", { name: /apply/i }));
    expect(onApply).toHaveBeenCalledWith(0);
  });

  it("shows penalties, accepted objections and the cache badge", () => {
    render(
      <VerdictCard
        verdict={makeVerdict({ penalties: { competition: 0.5 } })}
        objections={[
          {
            objection_id: "o1",
            dimension: "competition",
            text: "Three tools already do this",
            evidence_ids: [],
          },
        ]}
        cacheHit
      />,
    );
    expect(screen.getByText(/−0.5/)).toBeInTheDocument();
    expect(screen.getByText(/Three tools already do this/)).toBeInTheDocument();
    expect(screen.getByText("from cache")).toBeInTheDocument();
  });
});
