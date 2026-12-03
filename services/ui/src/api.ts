// Thin typed client for the gateway. Every URL is relative ("/api/..."): the browser talks only
// to the origin that served the page, and the Ingress routes /api to the gateway. Nothing here
// knows a host name, so the same bundle works in compose, on k3d and anywhere else.
import type {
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

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "content-type": "application/json" };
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
      else if (Array.isArray(data.detail)) message = data.detail.map((d: { msg: string }) => d.msg).join("; ");
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, message);
  }
  return (await res.json()) as T;
}

export const api = {
  register: (b: RegisterRequest) => request<TokenResponse>("POST", "/auth/register", b),
  login: (b: LoginRequest) => request<TokenResponse>("POST", "/auth/login", b),
  getProfile: () => request<Profile>("GET", "/profile"),
  putProfile: (b: ProfileIn) => request<Profile>("PUT", "/profile", b),
  validate: (b: ValidateRequest) => request<StartRunResponse>("POST", "/validate", b),
  getRun: (id: string) => request<Run>("GET", `/runs/${encodeURIComponent(id)}`),
  getEvents: (id: string, after = 0) => request<RunEvent[]>("GET", `/runs/${encodeURIComponent(id)}/events?after=${after}`),
  ideas: () => request<IdeaSummary[]>("GET", "/ideas"),
};
