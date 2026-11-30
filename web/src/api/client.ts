import { DEMO, DemoReadOnlyError, getApiUrl, getToken } from "../config";
import { sanitize } from "../lib/sanitize";
import type {
  Case, Compare, CreateRun, Diff, Eval, EvalSummary, Health, PullRequest, Run, RunList, Step, Usage, Verification, Watch,
} from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(sanitize(message));
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

const SAFE_ID = /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/;

/** Maps an API path to its file in the demo export, or null when the demo has no such file. */
export function demoPath(apiPath: string): string | null {
  const [path = "", query = ""] = apiPath.split("?");
  const params = new URLSearchParams(query);
  const seg = path.replace(/^\/api\//, "").split("/");
  if (seg.some((s) => s !== "" && (!SAFE_ID.test(s) || s.includes("..")))) return null;
  const [head, id, sub] = seg;
  if (head === "health" && seg.length === 1) return "health.json";
  if (head === "runs") {
    if (seg.length === 1) return "runs.json";
    if (seg.length === 2) return `runs/${id}.json`;
    if (seg.length === 3 && (sub === "steps" || sub === "diff" || sub === "verification")) return `runs/${id}/${sub}.json`;
    return null;
  }
  if (head === "cases") return seg.length === 1 ? "cases.json" : seg.length === 2 ? `cases/${id}.json` : null;
  if (head === "evals") {
    if (seg.length === 1) return "evals.json";
    if (seg.length === 2 && id === "compare") {
      const a = params.get("a") ?? "", b = params.get("b") ?? "";
      return SAFE_ID.test(a) && SAFE_ID.test(b) ? `evals/compare-${a}-${b}.json` : null;
    }
    if (seg.length === 2) return `evals/${id}.json`;
  }
  return null;
}

function demoUrl(file: string): string {
  return `${import.meta.env.BASE_URL}demo/${file}`;
}

/** The demo has one runs.json; filters and paging are applied here so the list behaves like the API. */
function filterDemoRuns(list: RunList, apiPath: string): RunList {
  const params = new URLSearchParams(apiPath.split("?")[1] ?? "");
  const status = params.get("status"), verdict = params.get("verdict"), source = params.get("source");
  const limit = Math.min(Number(params.get("limit") ?? 20) || 20, 100);
  const offset = Math.max(Number(params.get("offset") ?? 0) || 0, 0);
  const items = list.items.filter((r) =>
    (!status || r.status === status) && (!verdict || r.verdict === verdict) && (!source || r.source.includes(source)));
  return { items: items.slice(offset, offset + limit), total: items.length, limit, offset };
}

async function readError(res: Response): Promise<ApiError> {
  try {
    const body = (await res.json()) as { error?: { code?: string; message?: string } };
    if (body.error?.code) return new ApiError(res.status, body.error.code, body.error.message ?? res.statusText);
  } catch {
    // not JSON; fall through
  }
  return new ApiError(res.status, `http_${res.status}`, `The API answered ${res.status} ${res.statusText}.`);
}

async function send(url: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(url, init);
  } catch {
    throw new ApiError(0, "unreachable",
      `Can't reach the API at ${getApiUrl()}. Start it with "python -m autopilot.cli serve", or change the address in Settings.`);
  }
}

export async function getJson<T>(apiPath: string): Promise<T> {
  if (DEMO) {
    const file = demoPath(apiPath);
    if (!file) throw new ApiError(404, "not_in_demo", "This isn't part of the demo.");
    const res = await send(demoUrl(file), { headers: { Accept: "application/json" } });
    if (!res.ok) throw new ApiError(404, "not_in_demo", "This isn't part of the demo.");
    const data = (await res.json()) as T;
    return (file === "runs.json" ? filterDemoRuns(data as RunList, apiPath) : data) as T;
  }
  const res = await send(`${getApiUrl()}${apiPath}`, { headers: { Accept: "application/json" } });
  if (!res.ok) throw await readError(res);
  return (await res.json()) as T;
}

export async function postJson<T>(apiPath: string, body: unknown): Promise<T> {
  if (DEMO) throw new DemoReadOnlyError();
  const token = getToken();
  if (!token) throw new ApiError(401, "no_token", "Add your API token in Settings first.");
  const res = await send(`${getApiUrl()}${apiPath}`, {
    method: "POST",
    headers: { Accept: "application/json", "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw await readError(res);
  return (await res.json()) as T;
}

export interface RunFilters {
  status?: string;
  verdict?: string;
  source?: string;
  limit?: number;
  offset?: number;
}

function query(params: object): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "" && v !== null) q.set(k, String(v));
  const s = q.toString();
  return s ? `?${s}` : "";
}

const enc = encodeURIComponent;

export const api = {
  health: () => getJson<Health>("/api/health"),
  usage: () => getJson<Usage>("/api/usage"),
  watch: () => getJson<Watch>("/api/watch"),
  runs: (f: RunFilters = {}) => getJson<RunList>(`/api/runs${query(f)}`),
  run: (id: string) => getJson<Run>(`/api/runs/${enc(id)}`),
  steps: (id: string) => getJson<Step[]>(`/api/runs/${enc(id)}/steps`),
  diff: (id: string) => getJson<Diff>(`/api/runs/${enc(id)}/diff`),
  verification: (id: string) => getJson<Verification>(`/api/runs/${enc(id)}/verification`),
  cases: () => getJson<Case[]>("/api/cases"),
  case: (id: string) => getJson<Case>(`/api/cases/${enc(id)}`),
  evals: () => getJson<EvalSummary[]>("/api/evals"),
  eval: (name: string) => getJson<Eval>(`/api/evals/${enc(name)}`),
  compare: (a: string, b: string) => getJson<Compare>(`/api/evals/compare${query({ a, b })}`),
  createRun: (body: CreateRun) => postJson<Run>("/api/runs", body),
  cancel: (id: string) => postJson<Run>(`/api/runs/${enc(id)}/cancel`, {}),
  pr: (id: string, open: boolean) => postJson<PullRequest>(`/api/runs/${enc(id)}/pr`, open ? { open: true } : {}),
  /** SSE URL; `after` resumes after that event id (the server also honours Last-Event-ID). */
  eventsUrl: (id: string, after: number) => `${getApiUrl()}/api/runs/${enc(id)}/events${after > 0 ? `?after=${after}` : ""}`,
};
