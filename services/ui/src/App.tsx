import { useCallback, useEffect, useState } from "react";
import { ApiError, api, getToken, setToken } from "./api";
import { AuthForm } from "./components/AuthForm";
import { IdeaForm } from "./components/IdeaForm";
import { ProfileForm } from "./components/ProfileForm";
import { RunView } from "./components/RunView";
import type { IdeaSummary, Profile } from "./contracts";

type Tab = "idea" | "profile";

export function App() {
  const [loggedIn, setLoggedIn] = useState(() => getToken() !== null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [profileLoaded, setProfileLoaded] = useState(false);
  const [tab, setTab] = useState<Tab>("idea");
  const [runId, setRunId] = useState<string | null>(null);
  const [ideas, setIdeas] = useState<IdeaSummary[]>([]);

  const logout = useCallback(() => {
    setToken(null);
    setLoggedIn(false);
    setProfile(null);
    setProfileLoaded(false);
    setRunId(null);
  }, []);

  useEffect(() => {
    if (!loggedIn) return;
    api
      .getProfile()
      .then((p) => setProfile(p))
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) logout();
        if (err instanceof ApiError && err.status === 404) setTab("profile");
      })
      .finally(() => setProfileLoaded(true));
    api.ideas().then(setIdeas).catch(() => setIdeas([]));
  }, [loggedIn, logout]);

  return (
    <div className="app">
      <header className="top">
        <h1>Idea Validator</h1>
        {loggedIn && (
          <nav>
            <button className={tab === "idea" ? "tab active" : "tab"} onClick={() => setTab("idea")}>
              Validate
            </button>
            <button className={tab === "profile" ? "tab active" : "tab"} onClick={() => setTab("profile")}>
              Profile
            </button>
            <button className="link" onClick={logout}>
              Log out
            </button>
          </nav>
        )}
      </header>

      <main>
        {!loggedIn && <AuthForm onLoggedIn={() => setLoggedIn(true)} />}

        {loggedIn && profileLoaded && tab === "profile" && (
          <ProfileForm
            initial={profile}
            onSave={async (p) => {
              setProfile(await api.putProfile(p));
            }}
          />
        )}

        {loggedIn && profileLoaded && tab === "idea" && (
          <>
            {!profile && <p className="error">Save your profile first: verdicts depend on your hours and skills.</p>}
            <IdeaForm
              disabled={!profile}
              onSubmit={async (b) => {
                const r = await api.validate(b);
                setRunId(r.run_id);
                api.ideas().then(setIdeas).catch(() => undefined);
              }}
            />
            {runId && <RunView runId={runId} />}
            {ideas.length > 0 && (
              <div className="card">
                <h3>Your ideas</h3>
                <ul>
                  {ideas.map((i) => (
                    <li key={i.idea_id}>
                      {i.title} <span className="muted">· v{i.latest_version}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}
