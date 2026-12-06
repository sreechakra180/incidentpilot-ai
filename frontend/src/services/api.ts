import axios, { AxiosError } from "axios";

// Local dev: same-origin through the Vite proxy. Hosted (e.g. Vercel): VITE_API_URL = public backend origin.
// Only the backend URL is public; integration credentials stay on the server.
export const API_ORIGIN = ((import.meta.env.VITE_API_URL as string | undefined) ?? "").replace(/\/+$/, "");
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

api.interceptors.request.use((cfg) => {
  const k = operatorKey.get();
  if (k && cfg.method && cfg.method !== "get") cfg.headers.set("X-API-Key", k);
  return cfg;
});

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
