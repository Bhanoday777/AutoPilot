// Screenshots of every page in the demo build at the review widths, light and dark.
// Usage: node scripts/screens.mjs <baseUrl> <outDir> [widths=1440,1024,390] [pages=all]
// The base URL serves the demo build (vite --mode demo), which routes in the URL hash.
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "@playwright/test";

const [base = "http://localhost:5174/", out = "screens", widthArg = "1440,1024,390", pageArg = "all"] = process.argv.slice(2);
const PAGES = {
  dashboard: "#/",
  run: "#/runs/20261107-152317?step=9",
  "run-rejected": "#/runs/20261123-155611",
  runs: "#/runs",
  evals: "#/evals",
  eval: "#/evals/day6",
  compare: "#/evals/compare?a=baseline&b=day6",
  cases: "#/cases",
  case: "#/cases/semver-484",
  settings: "#/settings",
};
const widths = widthArg.split(",").map(Number);
const pages = pageArg === "all" ? Object.keys(PAGES) : pageArg.split(",");

mkdirSync(out, { recursive: true });
const browser = await chromium.launch();
const problems = [];
for (const scheme of ["light", "dark"]) {
  for (const width of widths) {
    const ctx = await browser.newContext({ viewport: { width, height: 900 }, colorScheme: scheme });
    const page = await ctx.newPage();
    page.on("pageerror", (e) => problems.push(`${scheme} ${width}: ${e.message}`));
    for (const name of pages) {
      await page.goto(base + PAGES[name], { waitUntil: "networkidle" });
      await page.waitForTimeout(400);
      await page.evaluate(() => window.scrollTo(0, 0));
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      if (overflow > 0) problems.push(`${name} ${width}px ${scheme}: page scrolls sideways by ${overflow}px`);
      await page.screenshot({ path: join(out, `${name}-${width}-${scheme}.png`), fullPage: true });
    }
    await ctx.close();
  }
}
await browser.close();
console.log(problems.length ? problems.join("\n") : "no horizontal overflow, no page errors");
