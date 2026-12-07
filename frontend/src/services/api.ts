import axios, { AxiosError } from "axios";

// Local dev: same-origin through the Vite proxy. Hosted (e.g. Vercel): VITE_API_URL = public backend origin.
// Only the backend URL is public; integration credentials stay on the server.
const RAW_API_ORIGIN = ((import.meta.env.VITE_API_URL as string | undefined) ?? "").trim().replace(/\/+$/, "");
export const API_ORIGIN =
  RAW_API_ORIGIN && !/^https?:\/\//i.test(RAW_API_ORIGIN) ? `https://${RAW_API_ORIGIN}` : RAW_API_ORIGIN;
export const api = axios.create({ baseURL: `${API_ORIGIN}/api`, timeout: 60_000 });

const KEY = "incidentpilot.operator_api_key";
export const operatorKey = {
  get: () => localStorage.getItem(KEY) ?? "",
  set: (v: string) => (v ? localStorage.setItem(KEY, v) : localStorage.removeItem(KEY)),
};
export const operatorName = {
  get: () => localStorage.getItem("incidentpilot.operator") ?? "oncall",
  set: (v: string) => localStorage.setItem("incidentpilot.operator", v || "oncall"),
};

export const authStorage = {
  getAccess: () => localStorage.getItem("incidentpilot.access_token") ?? "",
  getRefresh: () => localStorage.getItem("incidentpilot.refresh_token") ?? "",
  getOrgId: () => localStorage.getItem("incidentpilot.org_id") ?? "",
  setSession: (access: string, refresh?: string, orgId?: number | null) => {
    if (access) localStorage.setItem("incidentpilot.access_token", access);
    if (refresh) localStorage.setItem("incidentpilot.refresh_token", refresh);
    if (orgId != null) localStorage.setItem("incidentpilot.org_id", String(orgId));
  },
  setOrgId: (orgId: number) => localStorage.setItem("incidentpilot.org_id", String(orgId)),
  clear: () => {
    localStorage.removeItem("incidentpilot.access_token");
    localStorage.removeItem("incidentpilot.refresh_token");
    localStorage.removeItem("incidentpilot.org_id");
  },
};

api.interceptors.request.use((cfg) => {
  const k = operatorKey.get();
  if (k && cfg.method && cfg.method !== "get") cfg.headers.set("X-API-Key", k);
  const tok = authStorage.getAccess();
  if (tok) cfg.headers.set("Authorization", `Bearer ${tok}`);
  const orgId = authStorage.getOrgId();
  if (orgId) cfg.headers.set("X-Org-Id", orgId);
  return cfg;
});

let refreshPromise: Promise<string | null> | null = null;

async function refreshAccessToken(): Promise<string | null> {
  const refresh = authStorage.getRefresh();
  if (!refresh) return null;
  if (!refreshPromise) {
    refreshPromise = axios
      .post<{ access_token: string; refresh_token?: string }>(`${API_ORIGIN}/api/auth/refresh`, { refresh_token: refresh })
      .then((res) => {
        const next = res.data?.access_token;
        if (next) {
          authStorage.setSession(next, res.data?.refresh_token);
          return next;
        }
        return null;
      })
      .catch(() => null)
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

api.interceptors.response.use(
  (res) => res,
  async (err: AxiosError) => {
    const cfg = err.config as (typeof err.config & { _retried?: boolean }) | undefined;
    const url = cfg?.url ?? "";
    if (
      err.response?.status === 401 &&
      cfg &&
      !cfg._retried &&
      !url.includes("/auth/login") &&
      !url.includes("/auth/register") &&
      !url.includes("/auth/refresh")
    ) {
      cfg._retried = true;
      const nextToken = await refreshAccessToken();
      if (nextToken) {
        cfg.headers.set("Authorization", `Bearer ${nextToken}`);
        return api.request(cfg);
      }
      authStorage.clear();
      if (window.location.pathname !== "/auth" && window.location.pathname !== "/welcome") {
        window.location.assign("/auth");
      }
    }
    return Promise.reject(err);
  },
);

export function errorMessage(e: unknown): string {
  if (e instanceof AxiosError) {
    const d = e.response?.data as { error?: { message?: string }; detail?: unknown } | undefined;
    if (d?.error?.message) return d.error.message;
    if (typeof d?.detail === "string") return d.detail;
    if (Array.isArray(d?.detail)) return (d!.detail as { msg: string; loc: string[] }[]).map((x) => `${x.loc.at(-1)}: ${x.msg}`).join("; ");
    if (e.code === "ERR_NETWORK") return "Backend unreachable. Start it with: uvicorn app.main:app --port 8000";
    return e.message;
  }
  return String(e);
}

export const get = <T,>(url: string, params?: object) => api.get<T>(url, { params }).then((r) => r.data);
export const post = <T,>(url: string, body?: object) => api.post<T>(url, body ?? {}).then((r) => r.data);
export const patch = <T,>(url: string, body?: object) => api.patch<T>(url, body ?? {}).then((r) => r.data);
export const del = <T,>(url: string) => api.delete<T>(url).then((r) => r.data);
