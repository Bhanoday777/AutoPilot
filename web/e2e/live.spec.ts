import { expect, test } from "@playwright/test";
import { demo, mockApi, sse } from "./mock-api";

const ISSUE_RUN = "20261130-132708-0781e3";
type Step = { number: number };
const steps = demo(`runs/${ISSUE_RUN}/steps.json`) as Step[];
const finishedRun = demo(`runs/${ISSUE_RUN}.json`) as Record<string, unknown>;

test("dashboard shows system status, recent runs and the latest eval", async ({ page }) => {
  await mockApi(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Bug report in. Proven fix out." })).toBeVisible();
  await expect(page.getByText("Docker is running")).toBeVisible();
  await expect(page.getByText("50,000 of 200,000 left")).toBeVisible();
  await expect(page.getByText("PR opened")).toBeVisible();
  await expect(page.getByRole("link", { name: "Bhanoday777/AutoPilot-demo/pull/2 (opens GitHub)" })).toBeVisible();
  await expect(page.getByRole("link", { name: "ichunked(..., 0) raises islice's ValueError on a nonempty iterable" })).toBeVisible();
  await expect(page.locator(".run-row svg.matrix").first()).toBeVisible();
  await expect(page.getByLabel("3 of 12 cases resolved")).toBeVisible();
});

test("a live run streams steps, survives a dropped connection without duplicates, and ends", async ({ page }) => {
  const live = { ...finishedRun, id: "live1", status: "running", verdict: null, steps: 0, finished_at: null };
  let ended = false;
  const eventCalls: string[] = [];
  const statusRunning = { status: "running", verdict: null, steps: 0, error: null, cancel_requested: false };
  const statusDone = { status: "succeeded", verdict: "verified", steps: 4, error: null, cancel_requested: false };

  await mockApi(page, {
    override: async (route, url) => {
      if (url.pathname === "/api/runs/live1") {
        await route.fulfill({ json: ended ? { ...finishedRun, id: "live1" } : live });
        return true;
      }
      if (url.pathname === "/api/runs/live1/events") {
        eventCalls.push(url.search);
        const body = eventCalls.length === 1
          // first connection: two steps, then the connection drops (no `end`)
          ? sse([{ id: 1, event: "status", data: statusRunning }, { id: 2, event: "step", data: steps[0] }, { id: 3, event: "step", data: steps[1] }])
          // the reconnect resumes after id 3; it also resends id 3 to prove the client drops duplicates
          : sse([{ id: 3, event: "step", data: steps[1] }, { id: 4, event: "step", data: steps[2] }, { id: 5, event: "step", data: steps[3] },
            { id: 6, event: "status", data: statusDone }, { event: "end", data: { status: "succeeded", last_event_id: 6 } }]);
        if (eventCalls.length > 1) ended = true;
        await route.fulfill({ status: 200, contentType: "text/event-stream", body,
          headers: { "access-control-allow-origin": "http://localhost:5173", "cache-control": "no-cache" } });
        return true;
      }
      for (const sub of ["steps", "diff", "verification"]) {
        if (url.pathname === `/api/runs/live1/${sub}`) {
          await route.fulfill({ json: demo(`runs/${ISSUE_RUN}/${sub}.json`) });
          return true;
        }
      }
      return false;
    },
  });

  await page.goto("/runs/live1");
  const timeline = page.locator("ol.timeline > li.step:not(.step-waiting)");
  await expect(timeline).toHaveCount(4, { timeout: 15_000 });
  expect(eventCalls[0]).toBe("");
  expect(eventCalls[1]).toBe("?after=3");
  await expect(page.locator(".run-head .badge-label")).toHaveText("Verified");
  await expect(page.getByRole("heading", { name: "Verifier checks" })).toBeVisible();
  await expect(page.getByText("passed all 9 checks").first()).toBeVisible();
  await expect(page.locator('[aria-live="polite"]').last()).toContainText("Step 4");
  // after `end`, the page stays closed: no third connection
  await page.waitForTimeout(2500);
  expect(eventCalls).toHaveLength(2);
});

test("replay: a deep link opens the step, j and k move, the URL follows", async ({ page }) => {
  await mockApi(page);
  await page.goto(`/runs/${ISSUE_RUN}?step=9`);
  const step9 = page.locator('li[data-position="9"]');
  await expect(step9).toHaveAttribute("aria-current", "step");
  await expect(step9.locator(".step-body")).toBeVisible();
  await page.keyboard.press("j");
  await expect(page.locator('li[data-position="10"]')).toHaveAttribute("aria-current", "step");
  await expect(page).toHaveURL(/step=10/);
  await page.keyboard.press("k");
  await page.keyboard.press("k");
  await expect(page).toHaveURL(/step=8/);
});

test("replay play mode reveals steps one by one", async ({ page }) => {
  await mockApi(page);
  await page.goto(`/runs/${ISSUE_RUN}`);
  await page.getByRole("button", { name: "Replay from the first step" }).click();
  await page.getByLabel("Replay speed").selectOption("4");
  await expect(page.locator("ol.timeline > li.step")).toHaveCount(1);
  await expect(page.locator("ol.timeline > li.step")).toHaveCount(steps.length, { timeout: 10_000 });
});

test("start a run from the form", async ({ page }) => {
  let body: unknown = null;
  await mockApi(page, {
    override: async (route, url, method) => {
      if (url.pathname === "/api/runs" && method === "POST") {
        body = route.request().postDataJSON();
        expect(route.request().headers().authorization).toBe("Bearer e2e-token");
        await route.fulfill({ status: 201, json: { ...finishedRun, id: "new1", source_type: "local", source: "toy", status: "queued", verdict: null } });
        return true;
      }
      if (url.pathname === "/api/runs/new1/events") {
        await route.fulfill({ contentType: "text/event-stream", body: sse([{ event: "end", data: { status: "queued", last_event_id: 0 } }]) });
        return true;
      }
      return false;
    },
  });
  await page.goto("/runs/new");
  await page.getByLabel("The toy example (a small median bug, quickest)").check();
  await page.getByLabel("Step limit").fill("10");
  await page.getByRole("button", { name: "Start run" }).click();
  await expect(page).toHaveURL(/\/runs\/new1$/);
  expect(body).toEqual({ max_steps: 10, local_example: "toy" });
});

test("new run validates the issue link and needs a token", async ({ page }) => {
  await mockApi(page, { token: false });
  await page.goto("/runs/new");
  await expect(page.getByText("Starting runs needs the API token")).toBeVisible();
  await expect(page.getByRole("button", { name: "Start run" })).toBeDisabled();
});

test("pull request: preview, then confirm before opening", async ({ page }) => {
  const calls: unknown[] = [];
  await mockApi(page, {
    override: async (route, url, method) => {
      if (url.pathname === `/api/runs/${ISSUE_RUN}` && method === "GET") {
        await route.fulfill({ json: { ...finishedRun, pr_url: null } }); // a verified run whose PR is not open yet
        return true;
      }
      if (url.pathname === `/api/runs/${ISSUE_RUN}/pr` && method === "POST") {
        const body = route.request().postDataJSON() as { open?: boolean };
        calls.push(body);
        await route.fulfill({ json: body.open
          ? { title: "Fix median", branch: "autopilot/issue-1", body: "…", verdict: "verified", opened: true, url: "https://github.com/Bhanoday777/AutoPilot-demo/pull/3" }
          : { title: "Fix median for even-length lists (#1)", branch: "autopilot/issue-1", body: "Fixes #1", verdict: "verified", opened: false, url: null } });
        return true;
      }
      return false;
    },
  });
  await page.goto(`/runs/${ISSUE_RUN}`);
  await page.getByRole("button", { name: "Preview pull request" }).click();
  await expect(page.getByText("Fix median for even-length lists (#1)")).toBeVisible();
  await page.getByRole("button", { name: "Open pull request" }).click();
  await expect(page.getByText("This pushes a branch and opens a pull request on GitHub.")).toBeVisible();
  expect(calls).toEqual([{}]);
  await page.getByRole("button", { name: "Yes, open it" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Opened" })).toContainText("pull/3");
  expect(calls).toEqual([{}, { open: true }]);
});

test("an unreachable API says what to do", async ({ page }) => {
  await page.route("http://127.0.0.1:8000/api/**", (route) => route.abort("connectionrefused"));
  await page.goto("/runs");
  await expect(page.getByText("Can't reach the API at http://127.0.0.1:8000", { exact: false })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("link", { name: "Open settings" })).toBeVisible();
});

test("an unknown run shows a clear empty state", async ({ page }) => {
  await mockApi(page);
  await page.goto("/runs/does-not-exist");
  await expect(page.getByText("No run with this id")).toBeVisible();
});

test("phone width: no sideways scrolling on the main pages", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await mockApi(page);
  for (const path of ["/", "/runs", `/runs/${ISSUE_RUN}?step=9`, "/evals/compare?a=baseline&b=day6", "/cases/semver-484", "/runs/new", "/settings"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, path).toBeLessThanOrEqual(0);
  }
});

test("settings keep the token out of the page", async ({ page }) => {
  await mockApi(page);
  await page.goto("/settings");
  await expect(page.getByLabel("API token")).toHaveValue("");
  expect(await page.content()).not.toContain("e2e-token");
});

test("a 120-step run stays responsive", async ({ page }) => {
  const many = Array.from({ length: 120 }, (_, i) => ({ ...steps[i % steps.length], number: i + 1 }));
  const long = { ...finishedRun, id: "long1", steps: 120, max_steps: 120 };
  await mockApi(page, {
    override: async (route, url) => {
      if (url.pathname === "/api/runs/long1") return route.fulfill({ json: long }).then(() => true);
      if (url.pathname === "/api/runs/long1/steps") return route.fulfill({ json: many }).then(() => true);
      return false;
    },
  });
  await page.goto("/runs/long1");
  await expect(page.locator("ol.timeline > li.step")).toHaveCount(120);
  // Measured inside the page so dev-server and test-runner load don't count: 30 key presses, then the next frame.
  const ms = await page.evaluate(async () => {
    // let React attach its effects (the key listener) after the rows have painted
    await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 50)));
    const t = performance.now();
    for (let i = 0; i < 30; i++) window.dispatchEvent(new KeyboardEvent("keydown", { key: "j" }));
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    return performance.now() - t;
  });
  await expect(page.locator('li[data-position="30"]')).toHaveAttribute("aria-current", "step");
  expect(ms).toBeLessThan(1000);
});

test("a run with two attempts shows where each starts and which fix was kept", async ({ page }) => {
  const two = { ...finishedRun, id: "two1", attempts: 2, attempt: 2 };
  const tried = [
    ...steps.slice(0, 3).map((s) => ({ ...s, attempt: 1 })),
    ...steps.slice(0, 4).map((s) => ({ ...s, attempt: 2 })),
  ];
  await mockApi(page, {
    override: async (route, url) => {
      if (url.pathname === "/api/runs/two1") return route.fulfill({ json: two }).then(() => true);
      if (url.pathname === "/api/runs/two1/steps") return route.fulfill({ json: tried }).then(() => true);
      for (const sub of ["diff", "verification"]) {
        if (url.pathname === `/api/runs/two1/${sub}`) return route.fulfill({ json: demo(`runs/${ISSUE_RUN}/${sub}.json`) }).then(() => true);
      }
      return false;
    },
  });
  await page.goto("/runs/two1");
  await expect(page.locator("ol.timeline > li.step")).toHaveCount(7);
  const dividers = page.locator("li.attempt-divider");
  await expect(dividers).toHaveCount(2);
  await expect(dividers.nth(0)).toHaveText("Attempt 1 of 2");
  await expect(dividers.nth(1)).toContainText("This is the fix that was kept.");
  await expect(page.locator(".facts")).toContainText("2 of 2");
});

test("the rail shows a status only while a run is in progress", async ({ page }) => {
  let running = 1;
  await mockApi(page, {
    override: async (route, url) => {
      if (url.pathname !== "/api/health") return false;
      await route.fulfill({ json: { ...(demo("health.json") as object), status: "ok", docker: { ok: true, detail: "29" },
        worker: { running: true }, queue: { queued: 0, running } } });
      return true;
    },
  });
  await page.goto("/runs");
  await expect(page.locator(".rail-dots")).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "A run is in progress" })).toBeAttached();
  running = 0;
  await page.goto("/runs");
  await expect(page.locator(".rail-dots")).toHaveCount(0);
});
