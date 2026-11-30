import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { Page, Route } from "@playwright/test";

/** Mocks the local API (http://127.0.0.1:8000) with the real demo export as data. */
const DEMO = join(process.cwd(), "public", "demo");
export const demo = (file: string): unknown => JSON.parse(readFileSync(join(DEMO, file), "utf-8"));
export const API = "http://127.0.0.1:8000";
export const TOKEN = "e2e-token";

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body),
    headers: { "access-control-allow-origin": "http://localhost:5173" } });

export function sse(events: { id?: number; event: string; data: unknown }[]): string {
  return events.map((e) => `${e.id !== undefined ? `id: ${e.id}\n` : ""}event: ${e.event}\ndata: ${JSON.stringify(e.data)}\n\n`).join("");
}

export interface MockOptions {
  /** Extra handlers tried first; return true when handled. */
  override?: (route: Route, url: URL, method: string) => Promise<boolean> | boolean;
  token?: boolean;
}

export async function mockApi(page: Page, opts: MockOptions = {}): Promise<{ requests: string[] }> {
  const requests: string[] = [];
  if (opts.token !== false) {
    await page.addInitScript((t) => window.localStorage.setItem("autopilot.token", t), TOKEN);
  }
  const health = { ...(demo("health.json") as object), status: "ok", docker: { ok: true, detail: "Docker 27" }, worker: { running: true } };

  await page.route(`${API}/api/**`, async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const method = req.method();
    requests.push(`${method} ${url.pathname}${url.search}`);
    if (method === "OPTIONS") {
      return route.fulfill({ status: 204, headers: {
        "access-control-allow-origin": "http://localhost:5173",
        "access-control-allow-methods": "GET, POST",
        "access-control-allow-headers": "Authorization, Content-Type, Last-Event-ID",
      } });
    }
    if (opts.override && (await opts.override(route, url, method))) return;
    const p = url.pathname.replace(/^\/api\//, "");
    if (p === "health") return json(route, health);
    if (p === "watch") return json(route, { enabled: true, running: true, label: "autopilot", interval_seconds: 120, last_poll: "2026-11-30T12:00:00Z",
      repos: [{ repo: "Bhanoday777/AutoPilot-demo", auto_pr: true, error: null }],
      issues: [{ repo: "Bhanoday777/AutoPilot-demo", number: 1, title: "median() is wrong for even-length lists", issue_url: "https://github.com/Bhanoday777/AutoPilot-demo/issues/1",
        run_id: "20261107-152317", state: "pr_opened", pr_url: "https://github.com/Bhanoday777/AutoPilot-demo/pull/2", detail: null, updated_at: "2026-11-30T12:00:00Z" }] });
    if (p === "usage") return json(route, { window_hours: 24, providers: [{ name: "groq", tokens_24h: 150000, daily_budget: 200000, remaining: 50000 }] });
    if (p === "runs" && method === "GET") return json(route, demo("runs.json"));
    if (p === "evals/compare") return json(route, demo(`evals/compare-${url.searchParams.get("a")}-${url.searchParams.get("b")}.json`));
    try {
      return json(route, demo(`${p}.json`));
    } catch {
      return json(route, { error: { code: "not_found", message: "Not found." } }, 404);
    }
  });
  return { requests };
}
