// Design spike 2: two redesign directions built from the real demo export, screenshotted light + dark.
// Not part of the app. Usage: node design/redesign/build.mjs
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const here = dirname(fileURLToPath(import.meta.url));
const demo = join(here, "..", "..", "public", "demo");
const read = (p) => JSON.parse(readFileSync(join(demo, p), "utf-8"));
const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const fmt = (n) => Number(n).toLocaleString("en-US");
const dur = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;

// ---- real data -----------------------------------------------------------------------------------
const REPRO = "test_autopilot_repro";
function kind(s) {
  const r = s.result || "";
  if (!s.tool || s.tool === "finish") return "finish";
  if (r.startsWith("ERROR")) return "refused";
  if (s.tool === "run_tests") return r.startsWith("exit_code=0") ? "pass" : "fail";
  if (s.tool === "edit_file" || s.tool === "create_file") return "write";
  if (s.tool === "run_command") return r.startsWith("exit_code=0") ? "explore" : "fail";
  return "explore";
}
function story(steps) {
  const m = {};
  steps.forEach((s, i) => {
    const n = i + 1, k = kind(s), a = s.args || {}, path = a.path || "", target = a.target ?? "";
    if (!m.repro && s.tool === "create_file" && path.includes(REPRO) && k === "write") m.repro = n;
    if (m.repro && !m.reproduced && s.tool === "run_tests" && String(target).includes(REPRO) && k === "fail") m.reproduced = { n, out: s.result };
    if (m.reproduced && !m.fix && s.tool === "edit_file" && k === "write" && !path.startsWith("test")) m.fix = { n, path };
    if (m.fix && !m.fixed && s.tool === "run_tests" && String(target).includes(REPRO) && k === "pass") m.fixed = n;
    if (m.fix && !m.suite && s.tool === "run_tests" && !target && k === "pass") m.suite = n;
  });
  m.refused = steps.filter((s) => kind(s) === "refused").length;
  return m;
}
const manifest = read("manifest.json");
const runs = manifest.runs.map((id) => {
  const run = read(`runs/${id}.json`);
  const steps = read(`runs/${id}/steps.json`);
  const ver = read(`runs/${id}/verification.json`);
  let title = run.source, source = run.source;
  if (run.source_type === "case") { title = read(`cases/${run.source}.json`).issue_title; source = run.source; }
  if (run.source_type === "issue_url") {
    title = "median() returns wrong value for even-length lists"; // the issue's real title (GitHub issue #1)
    source = run.source.replace("https://github.com/", "").replace("/issues/", "#");
  }
  const passed = ver.checks.filter((c) => c.status === "pass").length;
  const scored = ver.checks.filter((c) => c.status !== "skip").length;
  return { id, run, steps, ver, title, source, passed, scored, story: story(steps) };
});
const R = runs.find((r) => r.id === "20261107-152317");
const diff = read(`runs/${R.id}/diff.json`).diff;

// ---- the signature element: a step ribbon over the whole step budget -----------------------------
function ribbon(steps, budget, { w = 8, gap = 3, h = 22, labels = false } = {}) {
  const width = budget * (w + gap);
  const parts = [];
  for (let i = 0; i < budget; i++) {
    const x = i * (w + gap), s = steps[i];
    if (!s) { parts.push(`<rect class="rb-empty" x="${x}" y="${h - 2}" width="${w}" height="2"/>`); continue; }
    const k = kind(s);
    const H = { explore: 7, write: 15, refused: 7, fail: h, pass: h, finish: h }[k];
    if (k === "refused") parts.push(`<rect class="rb-refused" x="${x + 0.75}" y="${h - H + 0.75}" width="${w - 1.5}" height="${H - 1.5}"/>`);
    else if (k === "finish") parts.push(`<path class="rb-finish" d="M${x} ${h} V${h - H} L${x + w} ${h - H + 5} L${x} ${h - H + 10}Z"/>`);
    else parts.push(`<rect class="rb-${k}" x="${x}" y="${h - H}" width="${w}" height="${H}"/>`);
  }
  const lab = labels ? `<text class="rb-lab" x="0" y="${h + 14}">1</text><text class="rb-lab" x="${width - gap}" y="${h + 14}" text-anchor="end">${budget}</text>` : "";
  return `<svg class="ribbon" viewBox="0 0 ${width} ${h + (labels ? 16 : 0)}" width="${width}" height="${h + (labels ? 16 : 0)}" role="img" aria-label="${steps.length} of ${budget} steps">${parts.join("")}${lab}</svg>`;
}

const ICON = {
  pass: '<svg class="i" viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" stroke-width="2"/></svg>',
  fail: '<svg class="i" viewBox="0 0 16 16" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" fill="none" stroke="currentColor" stroke-width="2"/></svg>',
  skip: '<svg class="i" viewBox="0 0 16 16" aria-hidden="true"><path d="M4 8h8" fill="none" stroke="currentColor" stroke-width="2"/></svg>',
};
const verdictWord = (v) => ({ verified: "Verified", rejected: "Rejected", unverified: "Unverified" })[v] ?? "Unverified";
const tone = (v) => ({ verified: "ok", rejected: "bad" })[v] ?? "warn";

function argLine(s) {
  const a = s.args || {};
  if (s.tool === "read_file") return `${a.path} ${a.line_start ?? a.start_line ?? 1}–${a.line_end ?? a.end_line ?? ""}`;
  if (s.tool === "search_code") return `“${a.pattern}”`;
  if (s.tool === "run_tests") return a.target || "full suite";
  return a.path || a.command || "";
}
function outLine(s) {
  const r = s.result || "", k = kind(s);
  if (k === "refused") return r.split("\n")[0].replace(/^ERROR:?\s*/, "").slice(0, 96);
  if (k === "pass" || k === "fail") return (r.match(/\d+ (?:passed|failed)[^\n]*/) || [k])[0];
  if (k === "finish") return "Finished: the full suite passed";
  return r.split("\n")[0].slice(0, 90);
}
function diffRows() {
  let o = 0, n = 0;
  return diff.split("\n").map((l) => {
    if (l.startsWith("diff --git")) return `<tr class="d-file"><td colspan="3">${esc(l.split(" b/")[1])}</td></tr>`;
    if (/^(index|---|\+\+\+|new file)/.test(l) || !l) return "";
    const h = l.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)/);
    if (h) { o = +h[1]; n = +h[2]; return ""; }
    if (l[0] === "+") return `<tr class="d-add"><td></td><td>${n++}</td><td>${esc(l.slice(1))}</td></tr>`;
    if (l[0] === "-") return `<tr class="d-del"><td>${o++}</td><td></td><td>${esc(l.slice(1))}</td></tr>`;
    return `<tr><td>${o++}</td><td>${n++}</td><td>${esc(l.slice(1))}</td></tr>`;
  }).join("");
}
const reproOut = (R.story.reproduced?.out || "").split("\n").filter((l) => /^\s*(assert|E\s)/.test(l)).slice(0, 4).join("\n");
const reproTest = (R.steps.find((s) => s.tool === "create_file")?.args?.content || "").trim();
const PHASES = (st, total) => [
  { name: "Explore", from: 1, to: (st.repro ?? total + 1) - 1 },
  { name: "Reproduce", from: st.repro, to: st.reproduced?.n },
  { name: "Fix", from: (st.reproduced?.n ?? 0) + 1, to: st.fix?.n },
  { name: "Verify", from: (st.fix?.n ?? 0) + 1, to: total },
].filter((p) => p.from && p.to && p.to >= p.from);

// ======================================================================================================
// Direction 1: FLIGHT STRIP. Air-traffic flight progress strips: every run is a strip of ruled fields;
// the magenta line is the route across the step budget. Archivo (width axis) for everything, Plex Mono
// only for code and paths. Numbers in tabular Archivo, not mono.
// ======================================================================================================
const D1 = {
  name: "1-flight-strip",
  fonts: "https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,400..800&family=IBM+Plex+Mono:wght@400;500&display=swap",
  css: `
:root{color-scheme:light;--bg:#ecece8;--strip:#fbfbf9;--ink:#171716;--mute:#5a5a55;--faint:#6d6d68;--rule:#c9c9c2;--rule2:#9a9a93;
--acc:#b0166c;--acc-w:#f4dcea;--ok:#2b7337;--ok-w:#dcebdc;--bad:#b2352a;--bad-w:#f5dedb;--warn:#8a5800;--warn-w:#f2e6cf;--add:#e1efe1;--del:#f6e1de;
--sans:"Archivo",system-ui,sans-serif;--mono:"IBM Plex Mono",ui-monospace,monospace}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#191918;--strip:#222221;--ink:#ededea;--mute:#adada7;--faint:#94948e;--rule:#3c3c39;--rule2:#5e5e5a;
--acc:#ee62ae;--acc-w:#3d2232;--ok:#74c47f;--ok-w:#1f3323;--bad:#f07568;--bad-w:#3d2421;--warn:#e8b04f;--warn-w:#3a2f1b;--add:#1f3122;--del:#3a2421}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:400 15px/1.45 var(--sans);font-variant-numeric:tabular-nums;font-variation-settings:"wdth" 100}
.mono{font-family:var(--mono);font-size:.86em}
.top{display:flex;align-items:center;gap:28px;padding:0 28px;height:52px}
.brand{font:800 18px var(--sans);font-variation-settings:"wdth" 70;letter-spacing:.01em;display:flex;gap:9px;align-items:center}
.brand i{display:inline-block;width:22px;height:3px;background:var(--acc)}
.top nav{display:flex;gap:4px}.top nav a{padding:6px 11px;color:var(--mute);font-weight:500}
.top nav a.on{color:var(--ink);background:var(--strip);box-shadow:inset 0 0 0 1px var(--rule)}
.top .new{margin-left:auto;font-weight:600;padding:7px 14px;background:var(--acc);color:#fff}
main{padding:8px 28px 48px;max-width:1440px;margin:0 auto;display:grid;gap:28px}
h2{font:700 15px var(--sans);font-variation-settings:"wdth" 75;letter-spacing:.02em;margin:0 0 10px;color:var(--mute)}
/* the strip */
.strip{display:grid;grid-template-columns:150px minmax(0,1fr) auto;background:var(--strip);border:1px solid var(--rule2)}
.strip>div{padding:14px 16px;border-right:1px solid var(--rule)}.strip>div:last-child{border-right:0}
.vblock{display:flex;flex-direction:column;justify-content:center;gap:2px}
.vblock b{font:800 24px var(--sans);font-variation-settings:"wdth" 70;display:flex;gap:6px;align-items:center}.vblock .i{width:20px;height:20px}
.vblock small{color:var(--mute)}
.t-ok{background:var(--ok-w);color:var(--ok)}.t-bad{background:var(--bad-w);color:var(--bad)}
.vblock small{color:inherit;opacity:.85}
.what h1{font:750 30px/1.1 var(--sans);font-variation-settings:"wdth" 72;margin:0 0 6px;letter-spacing:-.005em}
.what .src{color:var(--mute)}
.nums{display:grid;grid-template-columns:repeat(3,auto);gap:4px 26px;align-content:center}
.nums dt{font-size:12.5px;color:var(--mute)}.nums dd{margin:0;font:650 19px var(--sans);font-variation-settings:"wdth" 85}
.nums dd span{color:var(--faint);font-weight:500}
/* route */
.route{background:var(--strip);border:1px solid var(--rule2);border-top:0;padding:16px 16px 12px;display:grid;gap:8px}
.route-line{position:relative;height:22px}
.phases{display:grid;font:600 13px var(--sans);font-variation-settings:"wdth" 80;color:var(--mute)}
.phases div{border-left:2px solid var(--rule2);padding-left:7px}
.phases div.done{border-color:var(--acc);color:var(--ink)}
.milestones{display:flex;flex-wrap:wrap;gap:6px 22px;font-size:14px;color:var(--mute)}.milestones b{color:var(--ink);font-weight:600}
.ribbon .rb-empty{fill:var(--rule)}.ribbon .rb-explore{fill:var(--rule2)}.ribbon .rb-write{fill:var(--ink)}
.ribbon .rb-refused{fill:none;stroke:var(--bad);stroke-width:1.5}.ribbon .rb-fail{fill:var(--bad)}.ribbon .rb-pass{fill:var(--ok)}.ribbon .rb-finish{fill:var(--acc)}
.ribbon .rb-lab{font:500 11px var(--sans);fill:var(--faint)}
.track{position:relative}.track .line{position:absolute;left:0;top:11px;height:2px;background:var(--acc);opacity:.9}
/* body */
.cols{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:28px}
.phase{margin-bottom:14px}.phase h3{font:700 14px var(--sans);font-variation-settings:"wdth" 75;margin:0 0 4px;display:flex;gap:10px;align-items:baseline}
.phase h3 small{font-weight:500;color:var(--faint)}
.log{list-style:none;margin:0;padding:0;background:var(--strip);border:1px solid var(--rule)}
.log li{display:grid;grid-template-columns:30px 112px minmax(0,1fr);gap:0 10px;padding:6px 10px;border-top:1px solid var(--rule);align-items:baseline}
.log li:first-child{border-top:0}.log .n{color:var(--faint);font-size:13px;text-align:right}
.log .tool{font-weight:600}.log .arg{overflow-wrap:anywhere}.log .out{grid-column:3;font-size:13.5px;color:var(--mute)}
.log li.k-fail .out,.log li.k-refused .out{color:var(--bad)}.log li.k-pass .out{color:var(--ok)}
.log li.sel{box-shadow:inset 3px 0 var(--acc);background:var(--acc-w)}
.card{background:var(--strip);border:1px solid var(--rule);margin-bottom:18px}
.card h3{margin:0;padding:8px 12px;border-bottom:1px solid var(--rule);font:700 14px var(--sans);font-variation-settings:"wdth" 75;display:flex;justify-content:space-between}
.card h3 span{font-weight:500;color:var(--mute)}
.card pre{margin:0;padding:10px 12px;font:12.5px/1.5 var(--mono);white-space:pre-wrap}
.checks{display:grid;grid-template-columns:1fr 1fr;gap:0}.checks div{display:flex;gap:6px;align-items:center;padding:5px 12px;border-top:1px solid var(--rule);font-size:13.5px}
.checks .i{width:13px;height:13px;flex:none}.c-pass .i{color:var(--ok)}.c-skip .i{color:var(--faint)}
table.diff{width:100%;border-collapse:collapse;font:12.5px/1.55 var(--mono)}table.diff td{padding:0 8px;white-space:pre-wrap;vertical-align:top}
table.diff td:nth-child(-n+2){width:1%;color:var(--faint);text-align:right}.d-add td{background:var(--add)}.d-del td{background:var(--del)}
.d-file td{font-family:var(--sans);font-weight:650;padding:6px 10px;background:var(--bg)}
/* runs list as strips */
.runs{display:grid;gap:6px}
.rs{display:grid;grid-template-columns:6px minmax(0,1fr) 300px 132px;background:var(--strip);border:1px solid var(--rule)}
.rs>div{padding:9px 14px}.rs .stripe{padding:0}.rs .stripe.ok{background:var(--ok)}.rs .stripe.bad{background:var(--bad)}
.rs .t{font-weight:600;font-size:15.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.rs .s{color:var(--mute);font-size:13px}
.rs .rib{display:flex;align-items:center;border-left:1px solid var(--rule)}.rs .meta{border-left:1px solid var(--rule);font-size:14px}
.rs .meta b{display:flex;gap:5px;align-items:center}.rs .meta b.ok{color:var(--ok)}.rs .meta b.bad{color:var(--bad)}.rs .meta .i{width:14px;height:14px}
.legend{display:flex;gap:16px;font-size:13px;color:var(--mute);align-items:center;flex-wrap:wrap}.legend svg{vertical-align:middle;margin-right:4px}
`,
  body: () => {
    const st = R.story, total = R.steps.length, budget = R.run.max_steps;
    const ph = PHASES(st, total);
    const unit = 24; // ribbon slot width + gap
    const phaseCols = ph.map((p) => `${(p.to - p.from + 1) * unit}px`).join(" ") + " 1fr";
    const logRows = (from, to) => R.steps.slice(from - 1, to).map((s, i) => {
      const n = from + i, k = kind(s);
      return `<li class="k-${k}${n === 9 ? " sel" : ""}"><span class="n">${n}</span><span class="tool">${esc(s.tool ?? "finish")}</span><span class="arg mono">${esc(argLine(s))}</span><span class="out">${esc(outLine(s))}</span></li>`;
    }).join("");
    return `
<header class="top"><span class="brand"><i></i>AUTOPILOT</span>
<nav><a>Overview</a><a class="on">Runs</a><a>Evals</a><a>Cases</a></nav><a class="new">New run</a></header>
<main>
<section>
  <div class="strip">
    <div class="vblock t-ok"><b>${ICON.pass}Verified</b><small>${R.passed} of ${R.scored} checks</small></div>
    <div class="what"><h1>${esc(R.title)}</h1><div class="src"><span class="mono">${esc(R.source)}</span>, run ${R.id}, groq gpt-oss-120b</div></div>
    <dl class="nums"><div><dt>Steps</dt><dd>${total}<span>/${budget}</span></dd></div><div><dt>Time</dt><dd>${dur(R.run.elapsed_seconds)}</dd></div>
      <div><dt>Tokens</dt><dd>${fmt(R.run.prompt_tokens + R.run.completion_tokens)}</dd></div></dl>
  </div>
  <div class="route">
    <div class="phases" style="grid-template-columns:${phaseCols}">${ph.map((p) => `<div class="done">${p.name}</div>`).join("")}<div>Unused budget</div></div>
    <div class="track"><div class="line" style="width:${total * unit - 6}px;top:17px"></div>${ribbon(R.steps, budget, { w: 18, gap: 6, h: 34, labels: true })}</div>
    <div class="milestones">
      <span>Wrote a failing test, <b>step ${st.repro}</b></span><span>Reproduced the bug, <b>step ${st.reproduced.n}</b></span>
      <span>Changed <span class="mono">${esc(st.fix.path)}</span>, <b>step ${st.fix.n}</b></span><span>Test passes, <b>step ${st.fixed}</b></span><span>Full suite passes, <b>step ${st.suite}</b></span>
    </div>
  </div>
</section>
<div class="cols">
  <section><h2>Flight log</h2>
    ${ph.map((p) => `<div class="phase"><h3>${p.name}<small>steps ${p.from}–${p.to}</small></h3><ul class="log">${logRows(p.from, p.to)}</ul></div>`).join("")}
  </section>
  <section><h2>Evidence</h2>
    <div class="card"><h3>Before the fix <span>step ${st.reproduced.n}, the new test fails</span></h3><pre>${esc(reproOut)}</pre></div>
    <div class="card"><h3>The fix <span>+3 lines in 1 file</span></h3><table class="diff"><tbody>${diffRows()}</tbody></table></div>
    <div class="card"><h3>Verifier <span>${R.passed} of ${R.scored} passed</span></h3><div class="checks">${R.ver.checks.map((c) => `<div class="c-${c.status}">${ICON[c.status] || ICON.skip}${esc(c.name)}</div>`).join("")}</div></div>
  </section>
</div>
<section><h2>All runs</h2>
  <div class="legend">${ribbonLegend()}</div>
  <div class="runs" style="margin-top:8px">${runs.map((r) => `<div class="rs"><div class="stripe ${tone(r.run.verdict)}"></div>
    <div><div class="t">${esc(r.title)}</div><div class="s"><span class="mono">${esc(r.source)}</span></div></div>
    <div class="rib">${ribbon(r.steps, r.run.max_steps, { w: 8, gap: 3, h: 20 })}</div>
    <div class="meta"><b class="${tone(r.run.verdict)}">${r.run.verdict === "verified" ? ICON.pass : ICON.fail}${verdictWord(r.run.verdict)}</b>${r.steps.length} steps, ${dur(r.run.elapsed_seconds)}</div></div>`).join("")}</div>
</section>
</main>`;
  },
};

function ribbonLegend() {
  const one = (k, label) => `<span>${ribbon([{ tool: k.tool, result: k.result, args: {} }], 1, { w: 8, gap: 0, h: 16 })}${label}</span>`;
  return [one({ tool: "read_file", result: "x" }, "read or search"), one({ tool: "edit_file", result: "Edited" }, "edit"),
    one({ tool: "read_file", result: "ERROR: x" }, "refused by a guardrail"), one({ tool: "run_tests", result: "exit_code=1" }, "tests fail"),
    one({ tool: "run_tests", result: "exit_code=0" }, "tests pass"), one({ tool: null, result: "" }, "finish")].join("");
}

// ======================================================================================================
// Direction 2: RUN REPORT. Each run reads like a short incident report: a plain-language headline,
// the outcome in one sentence, then three numbered chapters (it is a real sequence: reproduce, fix,
// verify) with the evidence for each. The step log is the appendix. Schibsted Grotesk + JetBrains Mono,
// white page, teal ink accent; verified green shifted yellow so it never reads as the accent.
// ======================================================================================================
const D2 = {
  name: "2-run-report",
  fonts: "https://fonts.googleapis.com/css2?family=Schibsted+Grotesk:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500&display=swap",
  css: `
:root{color-scheme:light;--bg:#ffffff;--soft:#f4f4f2;--ink:#21211f;--mute:#5c5c57;--faint:#6e6e69;--rule:#e2e2de;--rule2:#c4c4be;
--acc:#0b6b68;--acc-w:#dff0ee;--ok:#3d7a20;--ok-w:#e7f1de;--bad:#b13a2f;--bad-w:#f7e3df;--warn:#8a5800;--add:#e8f1df;--del:#f7e5e1;
--sans:"Schibsted Grotesk",system-ui,sans-serif;--mono:"JetBrains Mono",ui-monospace,monospace}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#1c1c1b;--soft:#252524;--ink:#ecebe7;--mute:#adaba4;--faint:#93918b;--rule:#353533;--rule2:#4e4d49;
--acc:#4fc0b8;--acc-w:#1a3533;--ok:#8fc25c;--ok-w:#243020;--bad:#ef7366;--bad-w:#3b2522;--add:#232e1d;--del:#3a2522}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:400 16px/1.55 var(--sans)}
.band .facts b,table.diff,.item .sum{font-variant-numeric:tabular-nums}
pre,.mono,table.diff{font-variant-ligatures:none}
.mono{font-family:var(--mono);font-size:.84em}
.top{display:flex;align-items:center;gap:30px;padding:0 40px;height:60px;border-bottom:1px solid var(--rule)}
.brand{font-weight:800;font-size:18px;letter-spacing:-.01em}.top nav{display:flex;gap:22px;color:var(--mute);font-weight:500}.top nav .on{color:var(--ink)}
.top .new{margin-left:auto;font-weight:600;color:var(--acc)}
main{max-width:1180px;margin:0 auto;padding:40px 40px 64px}
.kicker{color:var(--mute);font-size:15px;margin:0 0 10px}.kicker a{color:var(--acc)}
h1{font:800 40px/1.08 var(--sans);letter-spacing:-.02em;margin:0;max-width:24ch}
.outcome{display:flex;gap:14px;align-items:flex-start;margin:22px 0 0;max-width:72ch;font-size:18px;line-height:1.5}
.badge{flex:none;display:inline-flex;align-items:center;gap:6px;padding:3px 10px 3px 8px;font-weight:700;font-size:15px;border-radius:999px;margin-top:2px}
.badge .i{width:15px;height:15px}.b-ok{background:var(--ok-w);color:var(--ok)}.b-bad{background:var(--bad-w);color:var(--bad)}
.band{margin:30px 0 8px;padding:18px 0;border-top:1px solid var(--rule);border-bottom:1px solid var(--rule);display:grid;grid-template-columns:auto 1fr;gap:28px;align-items:center}
.band .facts{display:flex;gap:28px;color:var(--mute);font-size:15px}.band .facts b{display:block;color:var(--ink);font-size:20px;font-weight:700}
.ribbon .rb-empty{fill:var(--rule2)}.ribbon .rb-explore{fill:var(--rule2)}.ribbon .rb-write{fill:var(--ink)}
.ribbon .rb-refused{fill:none;stroke:var(--bad);stroke-width:1.5}.ribbon .rb-fail{fill:var(--bad)}.ribbon .rb-pass{fill:var(--ok)}.ribbon .rb-finish{fill:var(--acc)}
.ribbon .rb-lab{font:500 11px var(--sans);fill:var(--faint)}
.chapters{display:grid;gap:44px;margin-top:40px}
.ch{display:grid;grid-template-columns:64px minmax(0,1fr) minmax(0,1.15fr);gap:0 28px}
.ch .no{font:800 44px/1 var(--sans);color:var(--acc);letter-spacing:-.03em}
.ch h2{font:700 24px/1.2 var(--sans);margin:2px 0 8px;letter-spacing:-.01em}.ch p{margin:0 0 10px;color:var(--mute);max-width:46ch}
.ch .steps-ref{font-size:14px;color:var(--faint)}
.panel{background:var(--soft);border-radius:10px;overflow:hidden}
.panel pre{margin:0;padding:14px 16px;font:13px/1.6 var(--mono);white-space:pre-wrap}
.panel .cap{padding:9px 16px;font-size:13.5px;color:var(--mute);border-bottom:1px solid var(--rule)}
table.diff{width:100%;border-collapse:collapse;font:13px/1.6 var(--mono)}table.diff td{padding:0 10px;white-space:pre-wrap;vertical-align:top}
table.diff td:nth-child(-n+2){width:1%;color:var(--faint);text-align:right}.d-add td{background:var(--add)}.d-del td{background:var(--del)}
.d-file td{font-family:var(--sans);font-weight:600;padding:9px 16px;color:var(--mute)}
.checks{list-style:none;margin:0;padding:6px 0;columns:2;column-gap:0}.checks li{display:flex;gap:8px;align-items:center;padding:5px 16px;font-size:14.5px;break-inside:avoid}
.checks .i{width:14px;height:14px;flex:none}.c-pass .i{color:var(--ok)}.c-skip .i{color:var(--faint)}
.appendix{margin-top:56px}.appendix summary{font-weight:700;font-size:18px;cursor:pointer}
.appendix ol{margin:14px 0 0;padding:0 0 0 2.2em;color:var(--mute);font-size:14.5px}.appendix li{padding:3px 0}.appendix li b{color:var(--ink);font-weight:600}
.feed{margin-top:72px;border-top:2px solid var(--ink);padding-top:16px}
.feed h3{font-size:22px;margin:0 0 6px;letter-spacing:-.01em}
.item{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:24px;padding:16px 0;border-bottom:1px solid var(--rule);align-items:center}
.item .tt{font-weight:700;font-size:17px;line-height:1.3}.item .sum{color:var(--mute);font-size:15px;margin-top:3px;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
`,
  body: () => {
    const st = R.story, total = R.steps.length, budget = R.run.max_steps;
    const sentence = (r) => {
      const s = r.story;
      if (r.run.verdict === "verified") return `Fixed in ${r.steps.length} steps: reproduced at step ${s.reproduced?.n ?? "?"}, verifier passed ${r.passed} of ${r.scored} checks.`;
      return `No verified fix after ${r.steps.length} steps${s.refused ? `, ${s.refused} calls refused by guardrails` : ""}. The verifier ${r.ver.summary.replace(/^rejected: /, "")}.`;
    };
    return `
<header class="top"><span class="brand">Autopilot</span><nav><span>Overview</span><span class="on">Runs</span><span>Evals</span><span>Cases</span></nav><a class="new">Start a run</a></header>
<main>
  <p class="kicker"><span class="mono">${esc(R.source)}</span> · <a>issue on GitHub</a></p>
  <h1>${esc(R.title)}</h1>
  <p class="outcome"><span class="badge b-ok">${ICON.pass}Verified</span><span>Autopilot reproduced the bug with a new test, changed one line range in <span class="mono">calc/stats.py</span>, and the verifier passed all ${R.passed} applicable checks. Ready to open as a pull request.</span></p>
  <div class="band">${ribbon(R.steps, budget, { w: 10, gap: 4, h: 26, labels: true })}
    <div class="facts"><span><b>${total} of ${budget}</b>steps</span><span><b>${dur(R.run.elapsed_seconds)}</b>minutes</span><span><b>${fmt(R.run.prompt_tokens + R.run.completion_tokens)}</b>tokens, groq</span></div></div>
  <div class="chapters">
    <section class="ch"><div class="no">1</div><div><h2>Reproduced the bug</h2><p>It wrote a test from the issue and ran it on the unchanged code. The test failed for the issue's reason.</p><span class="steps-ref">Steps ${st.repro}–${st.reproduced.n}</span></div>
      <div class="panel"><div class="cap">tests/test_autopilot_repro.py</div><pre>${esc(reproTest)}</pre><div class="cap" style="border-top:1px solid var(--rule)">Result on the old code</div><pre>${esc(reproOut)}</pre></div></section>
    <section class="ch"><div class="no">2</div><div><h2>Changed the code</h2><p>Even-length lists now average the two middle values. Three added lines, nothing removed.</p><span class="steps-ref">Step ${st.fix.n}</span></div>
      <div class="panel"><table class="diff"><tbody>${diffRows()}</tbody></table></div></section>
    <section class="ch"><div class="no">3</div><div><h2>Checked the fix</h2><p>The new test passes, the existing suite still passes, and the change is small and clean.</p><span class="steps-ref">Steps ${st.fixed}–${total}, then the verifier</span></div>
      <div class="panel"><ul class="checks">${R.ver.checks.map((c) => `<li class="c-${c.status}">${ICON[c.status] || ICON.skip}${esc(c.name)}</li>`).join("")}</ul></div></section>
  </div>
  <details class="appendix" open><summary>Every step (${total})</summary><ol>${R.steps.map((s) => `<li><b>${esc(s.tool ?? "finish")}</b> <span class="mono">${esc(argLine(s))}</span>: ${esc(outLine(s))}</li>`).join("")}</ol></details>
  <section class="feed"><h3>Recent runs</h3>${runs.map((r) => `<div class="item"><div><div class="tt">${esc(r.title)}</div>
    <div class="sum"><span class="badge ${r.run.verdict === "verified" ? "b-ok" : "b-bad"}">${r.run.verdict === "verified" ? ICON.pass : ICON.fail}${verdictWord(r.run.verdict)}</span>${esc(sentence(r))}</div></div>
    <div>${ribbon(r.steps, r.run.max_steps, { w: 9, gap: 3, h: 22 })}</div></div>`).join("")}</section>
</main>`;
  },
};

const page = (d) => `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${d.name}</title>
<link href="${d.fonts}" rel="stylesheet"><style>${d.css}</style></head><body>${d.body()}</body></html>`;

const out = join(here, "out");
mkdirSync(out, { recursive: true });
const browser = await chromium.launch();
for (const d of [D1, D2]) {
  const file = join(out, `${d.name}.html`);
  writeFileSync(file, page(d), "utf-8");
  for (const scheme of ["light", "dark"]) {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, colorScheme: scheme });
    const p = await ctx.newPage();
    await p.goto("file:///" + file.replace(/\\/g, "/"), { waitUntil: "networkidle" });
    await p.screenshot({ path: join(out, `${d.name}-${scheme}.png`), fullPage: true });
    await ctx.close();
  }
}
await browser.close();
console.log("written to", out);
