// API client. Requests go to /api (rewritten to the AegisOps API by next.config.ts).
// There is no sign-in: the dashboard runs on your own computer. These headers name you in the audit trail.
const YOU = { "X-AegisOps-User": "local-dev", "X-AegisOps-Roles": "viewer,operator,approver,admin" };

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = { "content-type": "application/json", ...YOU, ...(init.headers as Record<string, string>) };
  const res = await fetch(`/api/v1${path}`, { ...init, headers });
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

export const post = <T,>(path: string, body?: unknown) => api<T>(path, { method: "POST", body: JSON.stringify(body ?? {}) });
export const tool = <T,>(name: string, args: Record<string, unknown> = {}) => post<T>(`/tools/${name}`, args);
