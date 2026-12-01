// API client. Requests go to /api (rewritten to the AegisOps API by next.config.ts).
// Identity: until sign-in exists (Phase 12) the development identity headers are sent; the API refuses them in production.

export interface Identity { user: string; roles: string }
const KEY = "aegisops.identity";
export const DEFAULT_IDENTITY: Identity = { user: "local-dev", roles: "viewer,operator,approver,admin" };

export function getIdentity(): Identity {
  if (typeof window === "undefined") return DEFAULT_IDENTITY;
  try {
    const raw = window.localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as Identity) : DEFAULT_IDENTITY;
  } catch {
    return DEFAULT_IDENTITY;
  }
}

export function setIdentity(id: Identity): void {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(id));
  } catch {
    /* private window: identity lasts for this page only */
  }
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const id = getIdentity();
  const token = typeof window !== "undefined" ? safeToken() : null;
  const headers: Record<string, string> = { "content-type": "application/json", ...(init.headers as Record<string, string>) };
  if (token) headers.authorization = `Bearer ${token}`;
  else Object.assign(headers, { "X-AegisOps-User": id.user, "X-AegisOps-Roles": id.roles });
  const res = await fetch(`/api/v1${path}`, { ...init, headers });
  if (res.status === 401 && token && typeof window !== "undefined") {
    signOut();  // expired or revoked: sign in again
    window.location.assign("/login");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export interface Session { token: string; user: string; roles: string[]; expires_at: string }

export async function signIn(username: string, password: string): Promise<Session> {
  const res = await fetch("/api/v1/auth/login", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ username, password }) });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, body.detail ?? "Sign-in failed");
  const session: Session = { token: body.access_token, user: body.user.username, roles: body.user.roles, expires_at: body.expires_at };
  try {
    window.sessionStorage.setItem("aegisops.token", session.token);
    window.sessionStorage.setItem("aegisops.session", JSON.stringify({ ...session, token: undefined }));
  } catch {
    /* storage blocked: the session lasts for this page only */
  }
  return session;
}

export function signOut(): void {
  try {
    window.sessionStorage.removeItem("aegisops.token");
    window.sessionStorage.removeItem("aegisops.session");
  } catch {
    /* ignore */
  }
}

export function currentSession(): Omit<Session, "token"> | null {
  try {
    const raw = window.sessionStorage.getItem("aegisops.session");
    return raw && safeToken() ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function safeToken(): string | null {
  try {
    return window.sessionStorage.getItem("aegisops.token");
  } catch {
    return null;
  }
}

export const post = <T,>(path: string, body?: unknown) => api<T>(path, { method: "POST", body: JSON.stringify(body ?? {}) });
export const tool = <T,>(name: string, args: Record<string, unknown> = {}) => post<T>(`/tools/${name}`, args);
