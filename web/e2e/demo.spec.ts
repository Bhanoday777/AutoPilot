import { expect, test } from "@playwright/test";

// Smoke test of the built demo (vite build --mode demo, served by vite preview).
test("the demo works read-only from the exported files", async ({ page }) => {
  const external: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes("127.0.0.1") || r.url().includes(":8000")) external.push(r.url());
  });
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));

  await page.goto("./");
  await expect(page.getByText("A read-only demo")).toBeVisible();
  await expect(page.getByLabel("3 of 12 cases resolved")).toBeVisible();

  await page.getByRole("link", { name: "median() returns wrong value for even-length lists" }).click();
  await expect(page).toHaveURL(/#\/runs\/20261130-132708-0781e3/);
  await expect(page.locator("ol.timeline > li.step")).toHaveCount(11);
  await expect(page.getByRole("link", { name: /View the pull request/ })).toHaveAttribute("href", "https://github.com/Bhanoday777/AutoPilot-demo/pull/2");

  await page.goto("./#/runs/new");
  await expect(page.getByText("The demo is read-only")).toBeVisible();
  await expect(page.getByRole("button", { name: "Start run" })).toHaveCount(0);

  await page.goto("./#/settings");
  await expect(page.getByLabel("API token")).toHaveCount(0);

  await page.goto("./#/evals/compare?a=baseline&b=day6");
  await expect(page.getByText("Newly resolved").first()).toBeVisible();

  // a run that wasn't exported isn't linked
  await page.goto("./#/cases/semver-484");
  await expect(page.getByText("20261124-140339")).toBeVisible();
  await expect(page.getByRole("link", { name: "20261124-140339" })).toHaveCount(0);

  const stored = await page.evaluate(() => JSON.stringify({ ...window.localStorage }));
  expect(stored).not.toContain("token");
  expect(external).toEqual([]);
  expect(errors).toEqual([]);
});
