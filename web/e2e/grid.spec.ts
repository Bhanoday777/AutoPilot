import { expect, test, type Page } from "@playwright/test";
import { demo, mockApi, sse } from "./mock-api";

const ISSUE_RUN = "20261130-132708-0781e3";

const grid = (page: Page) => page.locator(".test-grid");
// the green layer of the last column: it is the last to turn green
const greenFill = (page: Page) =>
  page.locator(".test-grid .grid-col").last().locator(".col-green").evaluate((el) => getComputedStyle(el).opacity);

test.describe("the hero test grid", () => {
  test("plays once, then stops on the finished green frame", async ({ page }) => {
    await mockApi(page);
    await page.goto("/");
    await expect(grid(page)).toHaveAttribute("data-mode", "play");
    await expect(page.locator(".test-grid .col-red .cell")).toHaveCount(22 * 16);
    await expect(page.getByText("Verified").first()).toBeVisible({ timeout: 6000 });
    await expect.poll(() => greenFill(page), { timeout: 6000 }).toBe("1");
    // about one cell in thirty is hollow
    const hollow = await page.locator(".test-grid .col-red .cell.is-hollow").count();
    expect(hollow).toBeGreaterThan(5);
    expect(hollow).toBeLessThan(30);
  });

  test("is a still, finished frame under reduced motion", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await mockApi(page);
    await page.goto("/");
    await expect(grid(page)).toHaveAttribute("data-mode", "done");
    await expect(page.getByRole("button", { name: "Replay the proof" })).toHaveCount(0);
    expect(await greenFill(page)).toBe("1");
    const animation = await page.locator(".test-grid .col-green").first().evaluate((el) => getComputedStyle(el).animationName);
    expect(animation).toBe("none");
  });

  test("pauses while the tab is hidden", async ({ page }) => {
    await mockApi(page);
    await page.goto("/");
    await expect(grid(page)).toHaveAttribute("data-paused", "false");
    await page.evaluate(() => {
      Object.defineProperty(document, "hidden", { configurable: true, value: true });
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await expect(grid(page)).toHaveAttribute("data-paused", "true");
    await page.evaluate(() => {
      Object.defineProperty(document, "hidden", { configurable: true, value: false });
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await expect(grid(page)).toHaveAttribute("data-paused", "false");
  });

  test("Replay the proof starts the sequence again", async ({ page }) => {
    await mockApi(page);
    await page.goto("/");
    await expect(page.getByText("Verified").first()).toBeVisible({ timeout: 6000 });
    await page.waitForTimeout(400);
    await page.getByRole("button", { name: "Replay the proof" }).click();
    // back at the start: the "after the fix" row is hidden again until the sweep reaches it
    await expect(page.locator(".proof-after.is-shown")).toHaveCount(0);
    await expect(page.locator(".proof-after.is-shown")).toHaveCount(1, { timeout: 6000 });
  });

  test("the Settings switch turns the background off and keeps it off", async ({ page }) => {
    await mockApi(page);
    await page.goto("/settings");
    const toggle = page.getByRole("switch", { name: /test grid/i });
    await expect(toggle).toBeChecked();
    await toggle.uncheck({ force: true });
    await page.goto("/");
    await expect(page.locator(".test-grid")).toHaveCount(0);
    // the proof is still there, just without the animation
    await expect(page.getByText("After the fix").first()).toBeVisible();
    await page.goto("/settings");
    await page.getByRole("switch", { name: /test grid/i }).check({ force: true });
    await page.goto("/");
    await expect(grid(page)).toBeVisible();
  });

  test("costs under 2 ms of main-thread work per frame while it plays", async ({ page }) => {
    await mockApi(page);
    const cdp = await page.context().newCDPSession(page);
    await cdp.send("Performance.enable");
    await page.goto("/");
    await expect(grid(page)).toHaveAttribute("data-mode", "play");
    const metric = async () => {
      const { metrics } = await cdp.send("Performance.getMetrics");
      return Object.fromEntries(metrics.map((m) => [m.name, m.value])) as Record<string, number>;
    };
    await page.evaluate(() => {
      const w = window as unknown as { __frames: number; __stop: boolean };
      w.__frames = 0;
      w.__stop = false;
      const tick = () => { w.__frames++; if (!w.__stop) requestAnimationFrame(tick); };
      requestAnimationFrame(tick);
    });
    const a = await metric();
    await page.waitForTimeout(3200);
    const b = await metric();
    const frames = await page.evaluate(() => { (window as unknown as { __stop: boolean }).__stop = true; return (window as unknown as { __frames: number }).__frames; });
    const msPerFrame = ((b.TaskDuration! - a.TaskDuration!) * 1000) / Math.max(frames, 1);
    console.log(`grid: ${frames} frames in 3.2s, main-thread ${msPerFrame.toFixed(2)} ms/frame`);
    expect(msPerFrame).toBeLessThan(2);
  });
});

test("a live run with 60 steps stays responsive", async ({ page }) => {
  const base = demo(`runs/${ISSUE_RUN}/steps.json`) as { number: number }[];
  const many = Array.from({ length: 60 }, (_, i) => ({ ...base[i % base.length]!, number: i + 1 }));
  const finishedRun = demo(`runs/${ISSUE_RUN}.json`) as Record<string, unknown>;
  const live = { ...finishedRun, id: "live1", status: "running", verdict: null, steps: 0, finished_at: null };
  await mockApi(page, {
    override: async (route, url) => {
      if (url.pathname === "/api/runs/live1") { await route.fulfill({ json: live }); return true; }
      if (url.pathname === "/api/runs/live1/events") {
        await route.fulfill({ status: 200, contentType: "text/event-stream",
          headers: { "access-control-allow-origin": "http://localhost:5173", "cache-control": "no-cache" },
          body: sse([{ id: 1, event: "status", data: { status: "running", verdict: null, steps: 0, error: null, cancel_requested: false } },
            ...many.map((s, i) => ({ id: i + 2, event: "step", data: s }))]) });
        return true;
      }
      if (url.pathname === "/api/runs/live1/steps") { await route.fulfill({ json: many }); return true; }
      return false;
    },
  });
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Performance.enable");
  await page.goto("/runs/live1");
  await expect(page.locator("ol.timeline > li.step:not(.step-waiting)")).toHaveCount(60, { timeout: 20_000 });
  await expect(page.locator("svg.matrix").first()).toBeVisible();
  // keyboard movement across 60 steps is immediate
  const t0 = Date.now();
  for (let i = 0; i < 20; i++) await page.keyboard.press("j");
  const elapsed = Date.now() - t0;
  const { metrics } = await cdp.send("Performance.getMetrics");
  const m = Object.fromEntries(metrics.map((x) => [x.name, x.value])) as Record<string, number>;
  console.log(`60 steps: 20 j presses in ${elapsed} ms, script ${(m.ScriptDuration! * 1000).toFixed(0)} ms, layout ${(m.LayoutDuration! * 1000).toFixed(0)} ms`);
  expect(elapsed).toBeLessThan(4000);
});
