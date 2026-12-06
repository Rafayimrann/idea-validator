import { useState, type FormEvent } from "react";
import type { Compute, Goal, Profile, ProfileIn } from "../contracts";

const split = (s: string) =>
  s
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);

export function ProfileForm({
  initial,
  onSave,
}: {
  initial: Profile | null;
  onSave: (p: ProfileIn) => Promise<void>;
}) {
  const [skills, setSkills] = useState((initial?.skills ?? []).join(", "));
  const [interests, setInterests] = useState(
    (initial?.interests ?? []).join(", "),
  );
  const [hours, setHours] = useState(String(initial?.hours_per_week ?? 10));
  const [weeks, setWeeks] = useState(String(initial?.weeks_available ?? 12));
  const [team, setTeam] = useState(String(initial?.team_size ?? 1));
  const [compute, setCompute] = useState<Compute>(initial?.compute ?? "laptop");
  const [goal, setGoal] = useState<Goal>(initial?.goal ?? "portfolio");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const available = Number(hours) * Number(weeks) * Number(team);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSaved(false);
    try {
      await onSave({
        skills: split(skills),
        interests: split(interests),
        hours_per_week: Number(hours),
        weeks_available: Number(weeks),
        team_size: Number(team),
        compute,
        goal,
      });
      setSaved(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <form className="card" onSubmit={submit} aria-label="Profile">
      <h2>
        Your profile{" "}
        {initial && <span className="muted">(version {initial.version})</span>}
      </h2>
      <label>
        Skills <span className="muted">(comma separated)</span>
        <input
          value={skills}
          onChange={(e) => setSkills(e.target.value)}
          placeholder="python, react"
        />
      </label>
      <label>
        Interests <span className="muted">(comma separated)</span>
        <input
          value={interests}
          onChange={(e) => setInterests(e.target.value)}
          placeholder="education, finance"
        />
      </label>
      <div className="row">
        <label>
          Hours per week
          <input
            type="number"
            min={0}
            max={80}
            step={0.5}
            required
            value={hours}
            onChange={(e) => setHours(e.target.value)}
          />
        </label>
        <label>
          Weeks available
          <input
            type="number"
            min={1}
            max={52}
            required
            value={weeks}
            onChange={(e) => setWeeks(e.target.value)}
          />
        </label>
        <label>
          Team size
          <input
            type="number"
            min={1}
            max={10}
            required
            value={team}
            onChange={(e) => setTeam(e.target.value)}
          />
        </label>
      </div>
      <div className="row">
        <label>
          Compute
          <select
            value={compute}
            onChange={(e) => setCompute(e.target.value as Compute)}
          >
            <option value="laptop">Laptop</option>
            <option value="free_gpu">Free GPU (Colab/Kaggle)</option>
            <option value="paid">Paid cloud</option>
          </select>
        </label>
        <label>
          Goal
          <select
            value={goal}
            onChange={(e) => setGoal(e.target.value as Goal)}
          >
            <option value="startup">Startup</option>
            <option value="portfolio">Portfolio</option>
            <option value="course_project">Course project</option>
          </select>
        </label>
      </div>
      <p className="muted">
        Available build hours: {Number.isFinite(available) ? available : "–"}
      </p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {saved && (
        <p className="ok" role="status">
          Profile saved.
        </p>
      )}
      <button type="submit">Save profile</button>
    </form>
  );
}
