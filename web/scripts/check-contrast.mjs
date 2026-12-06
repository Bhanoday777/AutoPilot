// WCAG AA check for every text/background and edge/background token pair in tokens.css, light and dark.
// Usage: node scripts/check-contrast.mjs   (exits 1 when a pair fails; part of `npm run lint`)
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));

export function parseTokens(css) {
  const block = (re) => {
    const m = css.match(re);
    if (!m) throw new Error(`tokens.css: block not found: ${re}`);
    return Object.fromEntries([...m[1].matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})\b/g)].map((x) => [x[1], x[2]]));
  };
  const light = block(/^:root \{([\s\S]*?)\n\}/m);
  const dark = { ...light, ...block(/:root\[data-theme="dark"\] \{([\s\S]*?)\n\}/) };
  return { light, dark };
}

const lum = (hex) => {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
};
export const ratio = (a, b) => {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

const grounds = ["fog", "paper"];
/** [foreground, background, minimum ratio] */
export const PAIRS = [
  ...["pine", "moss", "faint", "pass-text", "fail-text", "warn-text"].flatMap((fg) => grounds.map((bg) => [fg, bg, 4.5])),
  ["pass-text", "pass-tint", 4.5], ["fail-text", "fail-tint", 4.5], ["warn-text", "warn-tint", 4.5],
  ["pine", "pass-tint", 4.5], ["pine", "fail-tint", 4.5], ["pine", "warn-tint", 4.5], ["moss", "fail-tint", 4.5],
  ["on-ink", "ink", 4.5], ["on-pass", "pass", 4.5],
  ["on-sunk", "sunk", 4.5], ["on-sunk-muted", "sunk", 4.5], ["on-sunk-faint", "sunk", 4.5],
  ["on-sunk", "sunk-add", 4.5], ["on-sunk", "sunk-del", 4.5], ["sunk-pass", "sunk", 4.5], ["sunk-fail", "sunk", 4.5],
  ["sunk-pass", "sunk-add", 4.5], ["sunk-fail", "sunk-del", 4.5], ["on-sunk-faint", "sunk-add", 4.5], ["on-sunk-faint", "sunk-del", 4.5],
  ["edge", "paper", 3], ["pass", "paper", 3], ["fail", "paper", 3],
];

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  const { light, dark } = parseTokens(readFileSync(join(here, "..", "src", "styles", "tokens.css"), "utf-8"));
  let fails = 0;
  for (const [theme, t] of [["light", light], ["dark", dark]]) {
    for (const [fg, bg, min] of PAIRS) {
      if (!t[fg] || !t[bg]) { console.error(`missing token in ${theme}: ${fg} or ${bg}`); fails++; continue; }
      const r = ratio(t[fg], t[bg]);
      if (r < min) { console.error(`FAIL ${theme}: ${fg} on ${bg} = ${r.toFixed(2)} (needs ${min})`); fails++; }
    }
  }
  if (fails) { console.error(`\ncheck-contrast: ${fails} failing pair(s)`); process.exit(1); }
  console.log(`check-contrast: all ${PAIRS.length * 2} pairs pass AA`);
}
