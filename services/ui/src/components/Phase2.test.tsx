import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { AgentPanel } from "./AgentPanel";
import { ApprovalDialog } from "./ApprovalDialog";
import { DiscoverResults } from "./DiscoverResults";
import { QuestionForm } from "./QuestionForm";

describe("QuestionForm (U5)", () => {
  it("needs every answer before continuing and sends the chosen values", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    render(
      <QuestionForm
        questions={[
          {
            question_id: "platform",
            text: "Web or mobile?",
            reason: "Mobile needs 60 more hours, which flips feasibility.",
            options: [
              {
                value: "web",
                label: "Web",
                estimated_hours: 120,
                feasibility_pass: true,
                append_text: "",
              },
              {
                value: "mobile",
                label: "Mobile",
                estimated_hours: 180,
                feasibility_pass: false,
                append_text: "",
              },
            ],
          },
        ]}
        onSubmit={onSubmit}
      />,
    );
    const go = screen.getByRole("button", { name: "Continue" });
    expect(go).toBeDisabled();
    expect(screen.getByText(/flips feasibility/)).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText(/Web/));
    await userEvent.click(go);
    expect(onSubmit).toHaveBeenCalledWith([
      { question_id: "platform", value: "web" },
    ]);
  });
});

describe("ApprovalDialog (U4)", () => {
  it("states the cost and sends the decision", async () => {
    const onDecide = vi.fn().mockResolvedValue(undefined);
    render(
      <ApprovalDialog
        approval={{
          step: "validate_ideas",
          description: "Validate 3 ideas",
          estimated_tokens: 27000,
          tokens_used: 100000,
          budget_tokens: 160000,
        }}
        onDecide={onDecide}
      />,
    );
    expect(screen.getByRole("dialog")).toHaveTextContent("27,000");
    await userEvent.click(screen.getByRole("button", { name: "Decline" }));
    expect(onDecide).toHaveBeenCalledWith(false);
  });
});

describe("AgentPanel (U3)", () => {
  it("lists agent events and the budget", () => {
    render(
      <AgentPanel
        events={[
          {
            run_id: "r",
            seq: 1,
            ts: "2026-01-01T00:00:00Z",
            type: "step_started",
            step: "debate",
            agent: "orchestrator",
            data: {},
            cost_usd: 0,
          },
          {
            run_id: "r",
            seq: 2,
            ts: "2026-01-01T00:00:01Z",
            type: "agent",
            step: "debate",
            agent: "skeptic",
            data: { agent: "skeptic", objections: 2 },
            cost_usd: 0,
          },
        ]}
        budget={{
          tokens_used: 4000,
          budget_tokens: 40000,
          steps: 3,
          max_steps: 30,
        }}
        cost={0}
      />,
    );
    expect(screen.getByText(/skeptic: objections: 2/)).toBeInTheDocument();
    expect(screen.getByLabelText("budget 10% used")).toBeInTheDocument();
  });
});

describe("DiscoverResults (U2)", () => {
  it("shows ranked survivors and defeated ideas", () => {
    render(
      <DiscoverResults
        result={{
          niches: ["dev tools"],
          rounds: [
            {
              round: 1,
              proposed: ["A", "B"],
              survived: ["A"],
              defeated: { B: ["already exists"] },
            },
          ],
          ideas: [
            {
              idea_id: "i1",
              rank: 1,
              title: "A",
              text: "Idea A",
              reason: "best score",
              verdict: "GO",
              score: 74,
              stability: "STABLE",
              niche: "dev tools",
            },
          ],
        }}
      />,
    );
    expect(screen.getByText("A")).toBeInTheDocument();
    expect(screen.getByText(/already exists/)).toBeInTheDocument();
  });
});
