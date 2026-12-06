import { useCallback, useEffect, useState } from "react";
import { ApiError, api, getToken, setToken } from "./api";
import { AuthForm } from "./components/AuthForm";
import { DiscoverForm } from "./components/DiscoverForm";
import { HistoryPage } from "./components/HistoryPage";
import { IdeaForm } from "./components/IdeaForm";
import { ProfileForm } from "./components/ProfileForm";
import { RunView } from "./components/RunView";
import type { IdeaSummary, Profile } from "./contracts";

type Tab = "idea" | "discover" | "history" | "profile";

const TABS: [Tab, string][] = [
  ["idea", "Validate"],
  ["discover", "Discover"],
  ["history", "History"],
  ["profile", "Profile"],
];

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

  const reloadIdeas = useCallback(() => {
    api
      .ideas()
      .then(setIdeas)
      .catch(() => setIdeas([]));
  }, []);

  const openRun = useCallback(
    (id: string, where: Tab = "idea") => {
      setRunId(id);
      setTab(where);
      reloadIdeas();
    },
    [reloadIdeas],
  );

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
    reloadIdeas();
  }, [loggedIn, logout, reloadIdeas]);

  return (
    <div className="app">
      <header className="top">
        <h1>Idea Validator</h1>
        {loggedIn && (
          <nav>
            {TABS.map(([t, label]) => (
              <button
                key={t}
                className={tab === t ? "tab active" : "tab"}
                onClick={() => setTab(t)}
              >
                {label}
              </button>
            ))}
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
            {!profile && (
              <p className="error">
                Save your profile first: verdicts depend on your hours and
                skills.
              </p>
            )}
            <IdeaForm
              disabled={!profile}
              onSubmit={async (b) => {
                const r = await api.validate(b);
                openRun(r.run_id);
              }}
            />
            {runId && <RunView runId={runId} onOpenRun={(id) => openRun(id)} />}
          </>
        )}

        {loggedIn && profileLoaded && tab === "discover" && (
          <>
            {!profile && (
              <p className="error">
                Save your profile first: ideas are fitted to your hours and
                skills.
              </p>
            )}
            <DiscoverForm
              disabled={!profile}
              onSubmit={async (b) => {
                const r = await api.discover(b);
                openRun(r.run_id, "discover");
              }}
            />
            {runId && (
              <RunView runId={runId} onOpenRun={(id) => openRun(id, "idea")} />
            )}
          </>
        )}

        {loggedIn && profileLoaded && tab === "history" && (
          <>
            <HistoryPage
              ideas={ideas}
              onOpenRun={(id) => openRun(id, "idea")}
            />
          </>
        )}
      </main>
    </div>
  );
}
