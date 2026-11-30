import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

/** The demo build is read-only and must never read, store or send an API token. */
async function loadDemo() {
  vi.resetModules();
  vi.stubEnv("MODE", "demo");
  const config = await import("../config");
  const client = await import("./client");
  return { config, client };
}

describe("demo mode guards", () => {
  beforeEach(() => {
    window.localStorage.setItem("autopilot.token", "secret-token-from-an-earlier-live-session");
    window.localStorage.setItem("autopilot.apiUrl", "http://127.0.0.1:9999");
  });
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    window.localStorage.clear();
  });

  it("never exposes a stored token or API address", async () => {
    const { config } = await loadDemo();
    expect(config.DEMO).toBe(true);
    expect(config.getToken()).toBe("");
    expect(config.getApiUrl()).toBe("");
  });

  it("refuses to save a token", async () => {
    const { config } = await loadDemo();
    expect(() => config.saveConnection("http://127.0.0.1:8000", "t")).toThrow(config.DemoReadOnlyError);
  });

  it("refuses every write before touching the network", async () => {
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);
    const { client, config } = await loadDemo();
    await expect(client.api.createRun({ local_example: "toy", max_steps: 25 })).rejects.toBeInstanceOf(config.DemoReadOnlyError);
    await expect(client.api.cancel("r")).rejects.toBeInstanceOf(config.DemoReadOnlyError);
    await expect(client.api.pr("r", true)).rejects.toBeInstanceOf(config.DemoReadOnlyError);
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("reads exported files instead of the API, without credentials", async () => {
    const fetchSpy = vi.fn(async () => new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 })));
    vi.stubGlobal("fetch", fetchSpy);
    const { client } = await loadDemo();
    await client.api.runs({ status: "succeeded" });
    const [url, init] = fetchSpy.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toMatch(/demo\/runs\.json$/);
    expect(JSON.stringify(init)).not.toContain("Authorization");
  });
});

describe("demoPath", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("maps API paths to exported files", async () => {
    const { client } = await loadDemo();
    const p = client.demoPath;
    expect(p("/api/health")).toBe("health.json");
    expect(p("/api/runs?limit=5")).toBe("runs.json");
    expect(p("/api/runs/20261107-152317")).toBe("runs/20261107-152317.json");
    expect(p("/api/runs/20261107-152317/diff")).toBe("runs/20261107-152317/diff.json");
    expect(p("/api/cases/semver-484")).toBe("cases/semver-484.json");
    expect(p("/api/evals/compare?a=baseline&b=day6")).toBe("evals/compare-baseline-day6.json");
    expect(p("/api/evals/day6")).toBe("evals/day6.json");
  });

  it("rejects anything that could escape the demo folder", async () => {
    const { client } = await loadDemo();
    expect(client.demoPath("/api/runs/..%2F..%2Fsecrets")).toBeNull();
    expect(client.demoPath("/api/runs/../health")).toBeNull();
    expect(client.demoPath("/api/runs/x/events")).toBeNull();
    expect(client.demoPath("/api/evals/compare?a=../x&b=day6")).toBeNull();
  });
});

describe("live mode", () => {
  beforeEach(() => vi.unstubAllEnvs());
  afterEach(() => {
    vi.unstubAllGlobals();
    window.localStorage.clear();
  });

  it("sends the token only on writes, as a bearer header", async () => {
    vi.resetModules();
    window.localStorage.setItem("autopilot.token", "tok123");
    const fetchSpy = vi.fn(async () => new Response(JSON.stringify({ id: "r" }), { status: 201 }));
    vi.stubGlobal("fetch", fetchSpy);
    const { api } = await import("./client");
    await api.run("r");
    await api.createRun({ local_example: "toy", max_steps: 25 });
    const calls = fetchSpy.mock.calls as unknown as [string, RequestInit][];
    expect(JSON.stringify(calls[0]![1])).not.toContain("tok123");
    expect((calls[1]![1].headers as Record<string, string>).Authorization).toBe("Bearer tok123");
    expect(calls[1]![0]).toBe("http://127.0.0.1:8000/api/runs");
  });

  it("turns API errors into readable, redacted messages", async () => {
    vi.resetModules();
    window.localStorage.setItem("autopilot.token", "tok123");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ error: { code: "run_finished", message: "Run is finished (C:\\Users\\someone\\x)" } }), { status: 409 })));
    const { api, ApiError } = await import("./client");
    const err = await api.cancel("r").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as InstanceType<typeof ApiError>).code).toBe("run_finished");
    expect((err as Error).message).not.toContain("someone");
  });
});

describe("sign-in link", () => {
  afterEach(() => {
    window.localStorage.clear();
    window.history.replaceState(null, "", "/");
  });

  it("stores the token from #token= and removes it from the address bar", async () => {
    vi.resetModules();
    vi.unstubAllEnvs();
    window.history.replaceState(null, "", "/runs?x=1#token=AbcdefGhijklmnopQrstuvwxyz_0123456789-xyz");
    const config = await import("../config");
    expect(config.consumeTokenFromHash()).toBe(true);
    expect(config.getToken()).toBe("AbcdefGhijklmnopQrstuvwxyz_0123456789-xyz");
    expect(window.location.hash).toBe("");
    expect(window.location.pathname + window.location.search).toBe("/runs?x=1");
  });

  it("ignores anything that doesn't look like a token, and the demo ignores it all", async () => {
    vi.resetModules();
    vi.unstubAllEnvs();
    window.history.replaceState(null, "", "/#token=short");
    const live = await import("../config");
    expect(live.consumeTokenFromHash()).toBe(false);
    window.history.replaceState(null, "", "/#token=AbcdefGhijklmnopQrstuvwxyz_0123456789-xyz");
    const { config } = await loadDemo();
    expect(config.consumeTokenFromHash()).toBe(false);
    expect(window.localStorage.getItem("autopilot.token")).toBeNull();
  });
});
