import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ProfileIn } from "../contracts";
import { ProfileForm } from "./ProfileForm";

describe("ProfileForm", () => {
  it("sends a typed profile and shows available hours", async () => {
    const saved: ProfileIn[] = [];
    render(
      <ProfileForm initial={null} onSave={async (p) => void saved.push(p)} />,
    );
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Skills/), "python, react ,");
    await user.clear(screen.getByLabelText("Team size"));
    await user.type(screen.getByLabelText("Team size"), "2");
    await user.selectOptions(screen.getByLabelText("Goal"), "startup");
    expect(screen.getByText("Available build hours: 240")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save profile" }));
    expect(saved).toEqual([
      {
        skills: ["python", "react"],
        interests: [],
        hours_per_week: 10,
        weeks_available: 12,
        team_size: 2,
        compute: "laptop",
        goal: "startup",
      },
    ]);
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Profile saved.",
    );
  });

  it("shows the server's error", async () => {
    render(
      <ProfileForm
        initial={null}
        onSave={async () => {
          throw new Error("hours_per_week: too large");
        }}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Save profile" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("too large");
  });
});
