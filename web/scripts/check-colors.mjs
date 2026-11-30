// Fails the build if any source file uses a blue, indigo, violet or purple colour.
// Checks hex, rgb()/hsl() values and named colours, plus utility classes like `text-blue-500`.
// A colour is banned when its hue is in 200°–300° and it is saturated enough to read as a hue
// (true greys and near-greys pass). Usage: node scripts/check-colors.mjs [files...]
import { readFileSync, readdirSync, statSync } from "node:fs";
import { extname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

export const BANNED_HUE = [200, 300];
const MIN_SATURATION = 0.15;
const SCANNED = new Set([".css", ".ts", ".tsx", ".html", ".svg"]);
const BANNED_NAMES = ["blue", "navy", "indigo", "violet", "purple", "slateblue", "royalblue", "dodgerblue",
  "steelblue", "cornflowerblue", "skyblue", "deepskyblue", "lightblue", "powderblue", "mediumpurple",
  "rebeccapurple", "darkviolet", "blueviolet", "mediumslateblue", "darkslateblue", "midnightblue", "lavender",
  "plum", "orchid", "thistle", "darkblue", "mediumblue", "cadetblue", "darkorchid", "mediumorchid"];
const CLASS_RE = /\b(?:bg|text|border|fill|stroke|ring|outline|from|via|to|shadow|accent|decoration|divide|caret)-(?:blue|indigo|violet|purple|sky)-\d{2,3}\b/g;

/** HSL hue (degrees) and saturation (0..1) of an RGB colour with channels 0..255. */
export function hueSat(r, g, b) {
  const [rn, gn, bn] = [r / 255, g / 255, b / 255];
  const max = Math.max(rn, gn, bn), min = Math.min(rn, gn, bn), d = max - min;
  const light = (max + min) / 2;
  if (d === 0) return { hue: 0, sat: 0 };
  const sat = d / (1 - Math.abs(2 * light - 1));
  let hue;
  if (max === rn) hue = ((gn - bn) / d) % 6;
  else if (max === gn) hue = (bn - rn) / d + 2;
  else hue = (rn - gn) / d + 4;
  hue = (hue * 60 + 360) % 360;
  return { hue, sat };
}

export function isBanned(r, g, b) {
  const { hue, sat } = hueSat(r, g, b);
  return sat >= MIN_SATURATION && hue >= BANNED_HUE[0] && hue <= BANNED_HUE[1];
}

function hexToRgb(hex) {
  let h = hex.slice(1);
  if (h.length === 3 || h.length === 4) h = [...h.slice(0, 3)].map((c) => c + c).join("");
  h = h.slice(0, 6);
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
}

/** Returns a list of { line, match, reason } problems in one file's text. */
export function findProblems(text, ext) {
  const problems = [];
  const lines = text.split(/\r?\n/);
  lines.forEach((line, i) => {
    const at = i + 1;
    for (const m of line.matchAll(/#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b/g)) {
      if (isBanned(...hexToRgb(m[0]))) problems.push({ line: at, match: m[0], reason: "hue in the blue–purple range" });
    }
    for (const m of line.matchAll(/rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)/g)) {
      if (isBanned(+m[1], +m[2], +m[3])) problems.push({ line: at, match: m[0], reason: "hue in the blue–purple range" });
    }
    for (const m of line.matchAll(/hsla?\(\s*(-?[\d.]+)(?:deg)?[\s,]+([\d.]+)%/g)) {
      const hue = ((+m[1] % 360) + 360) % 360;
      if (+m[2] / 100 >= MIN_SATURATION && hue >= BANNED_HUE[0] && hue <= BANNED_HUE[1]) {
        problems.push({ line: at, match: m[0], reason: "hue in the blue–purple range" });
      }
    }
    for (const m of line.matchAll(CLASS_RE)) problems.push({ line: at, match: m[0], reason: "banned colour class" });
    if (ext === ".css" || ext === ".svg" || ext === ".html") {
      const re = new RegExp(`(?:[:\\s,(])(${BANNED_NAMES.join("|")})(?=[\\s;,)!"']|$)`, "gi");
      for (const m of line.matchAll(re)) {
        if (/^\s*(?:\/\/|\/\*|\*)/.test(line)) continue;
        problems.push({ line: at, match: m[1], reason: "banned named colour" });
      }
    }
  });
  return problems;
}

function walk(dir, out = []) {
  for (const name of readdirSync(dir)) {
    if (name === "node_modules" || name.startsWith("dist") || name === "design") continue;
    const p = join(dir, name);
    if (statSync(p).isDirectory()) walk(p, out);
    else if (SCANNED.has(extname(p))) out.push(p);
  }
  return out;
}

const isMain = process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1];
if (isMain) {
  const root = join(fileURLToPath(import.meta.url), "..", "..");
  const files = process.argv.length > 2 ? process.argv.slice(2) : [...walk(join(root, "src")), join(root, "index.html")];
  let count = 0;
  for (const file of files) {
    for (const p of findProblems(readFileSync(file, "utf-8"), extname(file))) {
      count += 1;
      console.error(`${relative(root, file)}:${p.line}  ${p.match}  (${p.reason})`);
    }
  }
  if (count) {
    console.error(`\ncheck-colors: ${count} banned colour(s). Accent hues must stay outside ${BANNED_HUE[0]}°–${BANNED_HUE[1]}°.`);
    process.exit(1);
  }
  console.log(`check-colors: ${files.length} files clean`);
}
