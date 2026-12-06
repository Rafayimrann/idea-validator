// Thin typed client for the gateway. Every URL is relative ("/api/..."): the browser talks only
// to the origin that served the page, and the Ingress routes /api to the gateway. Nothing here
// knows a host name, so the same bundle works in compose, on k3d and anywhere else.
import type {
  CompareResponse,
  DiscoverRequest,
  IdeaDetail,
  IdeaSummary,
  LoginRequest,
  Profile,
  ProfileIn,
  RegisterRequest,
  Run,
  RunEvent,
  StartRunResponse,
  TokenResponse,
  ValidateRequest,
  Verdict,
} from "./contracts";

const TOKEN_KEY = "idea-validator-token";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* private mode: the session just won't survive a reload */
  }
}

async function request<T>(
  method: string,
  path: string,
  body?: unknown,
): Promise<T> {
  const headers: Record<string, string> = {
    "content-type": "application/json",
  };
  const token = getToken();
  if (token) headers.authorization = `Bearer ${token}`;
  const res = await fetch(`/api${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") message = data.detail;
      else if (Array.isArray(data.detail))
        message = data.detail.map((d: { msg: string }) => d.msg).join("; ");
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, message);
  }
  return (await res.json()) as T;
}

export interface ChallengeResult {
  result: {
    dimension: string;
    outcome: "defended" | "removed";
    reason: string;
  };
  verdict: Verdict;
}

const enc = encodeURIComponent;

export const api = {
  register: (b: RegisterRequest) =>
    request<TokenResponse>("POST", "/auth/register", b),
  login: (b: LoginRequest) => request<TokenResponse>("POST", "/auth/login", b),
  getProfile: () => request<Profile>("GET", "/profile"),
  putProfile: (b: ProfileIn) => request<Profile>("PUT", "/profile", b),
  validate: (b: ValidateRequest) =>
    request<StartRunResponse>("POST", "/validate", b),
  discover: (b: DiscoverRequest) =>
    request<StartRunResponse>("POST", "/discover", b),
  getRun: (id: string) => request<Run>("GET", `/runs/${enc(id)}`),
  getEvents: (id: string, after = 0) =>
    request<RunEvent[]>("GET", `/runs/${enc(id)}/events?after=${after}`),
  answer: (id: string, answers: { question_id: string; value: string }[]) =>
    request<unknown>("POST", `/runs/${enc(id)}/answer`, { answers }),
  approve: (id: string, approve: boolean) =>
    request<unknown>("POST", `/runs/${enc(id)}/approve`, { approve }),
  ideas: () => request<IdeaSummary[]>("GET", "/ideas"),
  versions: (ideaId: string) =>
    request<IdeaDetail>("GET", `/ideas/${enc(ideaId)}/versions`),
  whatif: (ideaId: string, version: number, suggestion: number, note = "") =>
    request<StartRunResponse>("POST", `/ideas/${enc(ideaId)}/whatif`, {
      version,
      suggestion,
      note,
    }),
  challenge: (ideaId: string, version: number, dimension: string) =>
    request<ChallengeResult>("POST", `/ideas/${enc(ideaId)}/challenge`, {
      version,
      dimension,
    }),
  compare: (a: string, b: string) =>
    request<CompareResponse>("GET", `/compare?a=${enc(a)}&b=${enc(b)}`),
};

/** Live run events over Server-Sent Events. EventSource cannot send headers, so the token goes in
 *  the query string (the gateway accepts it only on this stream). Returns a function that closes it. */
export function streamEvents(
  runId: string,
  onEvent: (e: RunEvent) => void,
  onEnd: () => void,
): () => void {
  if (typeof EventSource === "undefined") return () => undefined;
  const token = getToken() ?? "";
  const es = new EventSource(
    `/api/runs/${enc(runId)}/events?stream=1&access_token=${enc(token)}`,
  );
  const handler = (msg: MessageEvent) => {
    try {
      onEvent(JSON.parse(msg.data) as RunEvent);
    } catch {
      /* ignore malformed events */
    }
  };
  for (const t of [
    "status",
    "step_started",
    "step_finished",
    "tool_call",
    "llm_call",
    "error",
    "question",
    "approval",
    "cache_hit",
    "agent",
    "budget",
  ]) {
    es.addEventListener(t, handler as EventListener);
  }
  es.addEventListener("end", () => {
    es.close();
    onEnd();
  });
  return () => es.close();
}
