// Throwaway design spike: renders the run page for two design directions from the real demo export,
// then screenshots each in light and dark with Playwright. Not part of the app.
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const here = dirname(fileURLToPath(import.meta.url));
const demo = join(here, "..", "..", "public", "demo");
const RUN = "20261107-152317";
const read = (p) => JSON.parse(readFileSync(join(demo, p), "utf-8"));
const run = read(`runs/${RUN}.json`);
const steps = read(`runs/${RUN}/steps.json`);
const verification = read(`runs/${RUN}/verification.json`);
const diff = read(`runs/${RUN}/diff.json`).diff;

const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const fmt = (n) => n.toLocaleString("en-US");
const t0 = new Date(steps[0].timestamp).getTime();
const rel = (ts) => { const s = Math.round((new Date(ts).getTime() - t0) / 1000); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
const argLine = (s) => {
  const a = s.args || {};
  if (s.tool === "read_file") return `${a.path}  ${a.line_start ?? a.start_line ?? 1}–${a.line_end ?? a.end_line ?? ""}`;
  if (s.tool === "search_code") return `"${a.pattern}"${a.file_glob ? `  in ${a.file_glob}` : ""}`;
  if (s.tool === "run_tests") return a.target ? a.target : "full suite";
  if (s.tool === "edit_file" || s.tool === "create_file") return a.path;
  return Object.values(a).join(" ");
};
const outcome = (s) => {
  const r = s.result || "";
  if (r.startsWith("ERROR")) return { kind: "error", text: r.split("\n")[0].slice(7, 90) };
  if (r.startsWith("exit_code=0")) return { kind: "pass", text: (r.match(/\d+ passed[^\n]*/) || ["passed"])[0] };
  if (r.startsWith("exit_code=")) return { kind: "fail", text: (r.match(/\d+ failed[^\n]*/) || ["failed"])[0] };
  return { kind: "ok", text: r.split("\n")[0].slice(0, 90) };
};
const EXPANDED = new Set([7, 9]);
const SELECTED = 9;

const ICON = {
  pass: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>',
  fail: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>',
  warn: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 3v6M8 11.5v1.5" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>',
  skip: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 8h8" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>',
};

function stepsHtml() {
  return steps.map((s) => {
    const o = outcome(s);
    const finish = s.tool === null;
    const body = EXPANDED.has(s.number)
      ? `<pre class="result">${esc(s.result.slice(0, 900))}</pre>` : "";
    return `<li class="step ${s.number === SELECTED ? "is-selected" : ""} o-${o.kind}" ${EXPANDED.has(s.number) ? "data-open" : ""}>
      <span class="num">${s.number}</span>
      <span class="time">${rel(s.timestamp)}</span>
      <div class="entry">
        <div class="call"><span class="tool">${finish ? "finish" : esc(s.tool)}</span><span class="args">${esc(finish ? "summary accepted after a green suite" : argLine(s))}</span></div>
        <div class="out out-${o.kind}">${ICON[o.kind === "error" || o.kind === "fail" ? "fail" : o.kind === "pass" ? "pass" : "skip"]}<span>${esc(finish ? "Run finished" : o.text)}</span></div>
        ${body}
      </div>
    </li>`;
  }).join("\n");
}

function checksHtml() {
  return verification.checks.map((c) => `<li class="check c-${c.status}">${ICON[c.status]}<span class="cname">${esc(c.name)}</span><span class="creason">${esc(c.reason)}</span></li>`).join("");
}

function diffHtml() {
  let oldN = 0, newN = 0;
  return diff.split("\n").filter((l) => !l.startsWith("index ")).map((l) => {
    if (l.startsWith("diff --git")) return `<tr class="d-file"><td colspan="3">${esc(l.split(" b/")[1])}</td></tr>`;
    if (l.startsWith("---") || l.startsWith("+++") || l.startsWith("new file")) return "";
    const h = l.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)/);
    if (h) { oldN = +h[1]; newN = +h[2]; return `<tr class="d-hunk"><td colspan="3">${esc(l)}</td></tr>`; }
    if (l.startsWith("+")) return `<tr class="d-add"><td></td><td>${newN++}</td><td>${esc(l)}</td></tr>`;
    if (l.startsWith("-")) return `<tr class="d-del"><td>${oldN++}</td><td></td><td>${esc(l)}</td></tr>`;
    if (!l) return "";
    return `<tr><td>${oldN++}</td><td>${newN++}</td><td>${esc(l)}</td></tr>`;
  }).join("");
}

const issueTitle = "median() returns wrong value for even-length lists";
const page = (dir) => `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Run ${RUN}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="${dir.fonts}" rel="stylesheet"><style>${dir.css}</style></head>
<body><header class="bar"><span class="brand">Autopilot</span><nav><a>Dashboard</a><a aria-current="page">Runs</a><a>Evals</a><a>Cases</a><a>New run</a></nav></header>
<main>
  <section class="runhead">
    <div class="title">
      <p class="crumb"><a>Runs</a> / <span class="mono">${RUN}</span></p>
      <h1>Issue #1: ${esc(issueTitle)}</h1>
      <p class="src mono">Bhanoday777/AutoPilot-demo#1</p>
    </div>
    <div class="verdict v-verified" role="status">${ICON.pass}<span>Verified</span><small>9 of 9 checks passed</small></div>
    <dl class="readouts">
      <div><dt>Status</dt><dd>Finished</dd></div>
      <div><dt>Elapsed</dt><dd class="mono">3:02</dd></div>
      <div><dt>Steps</dt><dd class="mono">${run.steps}<span class="of">/25</span></dd></div>
      <div><dt>LLM calls</dt><dd class="mono">${run.llm_calls}</dd></div>
      <div><dt>Tokens</dt><dd class="mono">${fmt(run.prompt_tokens + run.completion_tokens)}</dd></div>
      <div><dt>Model</dt><dd class="mono">${esc(run.provider)} ${esc(run.model)}</dd></div>
    </dl>
  </section>
  <div class="grid">
    <section class="timeline" aria-label="Steps"><h2>Steps</h2><ol>${stepsHtml()}</ol></section>
    <aside>
      <section class="panel"><h2>Verification</h2><ul class="checks">${checksHtml()}</ul></section>
      <section class="panel"><h2>Final diff</h2><table class="diff mono"><tbody>${diffHtml()}</tbody></table></section>
      <section class="panel pr"><h2>Pull request</h2><p>The dry run builds the PR from this run's saved verification. Opening it replays the fix in a fresh sandbox and checks it again.</p>
        <div class="actions"><button class="btn">Preview PR description</button><button class="btn primary">Open pull request</button></div></section>
    </aside>
  </div>
</main></body></html>`;

// ---- Direction A: Magenta Line --------------------------------------------------------------------
const A = {
  name: "a-magenta-line",
  fonts: "https://fonts.googleapis.com/css2?family=Barlow+Semi+Condensed:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap",
  css: `
:root{color-scheme:light dark;
--bg:#f3f3f1;--surface:#fbfbfa;--raised:#ffffff;--line:#d6d6d1;--line-strong:#b9b9b3;--text:#1b1b1a;--muted:#5b5b57;--faint:#868681;
--accent:#b0166c;--accent-weak:#f6e1ec;--ok:#2f7a3b;--ok-weak:#e3f0e4;--bad:#b8382c;--bad-weak:#f7e3e0;--warn:#9a6300;--warn-weak:#f5ead6;
--add:#e6f1e6;--del:#f8e6e3;--font:"Barlow Semi Condensed",system-ui,sans-serif;--mono:"IBM Plex Mono",ui-monospace,monospace;--r:3px}
@media (prefers-color-scheme:dark){:root{
--bg:#1d1d1c;--surface:#232322;--raised:#2a2a28;--line:#383836;--line-strong:#4b4b48;--text:#ececea;--muted:#a6a6a0;--faint:#7a7a75;
--accent:#ec5aa9;--accent-weak:#3a2230;--ok:#6cc178;--ok-weak:#1f3323;--bad:#ef6a5e;--bad-weak:#3b2320;--warn:#e7ad45;--warn-weak:#3a2f1b;
--add:#1e3122;--del:#3a2421}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}body{margin:0;background:var(--bg);color:var(--text);font:400 15px/1.45 var(--font);font-feature-settings:"tnum"}
.mono,pre,code,.num,.time{font-family:var(--mono);font-variant-numeric:tabular-nums}
.bar{display:flex;align-items:center;gap:32px;height:48px;padding:0 24px;border-bottom:1px solid var(--line);background:var(--surface)}
.brand{font-weight:600;font-size:17px;letter-spacing:.01em}.bar nav{display:flex;gap:20px;font-size:15px;color:var(--muted)}
.bar nav a{padding:13px 0}.bar nav a[aria-current]{color:var(--text);box-shadow:inset 0 -2px var(--accent)}
main{padding:24px 24px 48px;max-width:1440px;margin:0 auto}
.runhead{display:grid;grid-template-columns:1fr auto;gap:12px 32px;padding-bottom:16px;border-bottom:1px solid var(--line)}
.crumb{margin:0;color:var(--muted);font-size:14px}.crumb a{color:var(--muted)}
h1{margin:4px 0 2px;font-weight:600;font-size:26px;line-height:1.15;letter-spacing:-.005em}.src{margin:0;color:var(--faint);font-size:13px}
.verdict{align-self:start;display:grid;grid-template-columns:auto auto;align-items:center;column-gap:8px;padding:8px 12px;border:1.5px solid currentColor;border-radius:var(--r)}
.verdict svg{width:18px;height:18px}.verdict span{font-weight:600;font-size:18px}.verdict small{grid-column:2;font-size:13px;color:var(--muted)}
.v-verified{color:var(--ok)}
.readouts{grid-column:1/-1;display:flex;flex-wrap:wrap;gap:0;margin:8px 0 0}
.readouts div{padding:6px 20px 0 0;margin-right:20px;border-right:1px solid var(--line)}.readouts div:last-child{border:0}
dt{font-size:13px;color:var(--muted)}dd{margin:0;font-size:17px;font-weight:500}.of{color:var(--faint)}
.grid{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);gap:32px;margin-top:24px}
h2{font-size:16px;font-weight:600;margin:0 0 12px}
.timeline ol{list-style:none;margin:0;padding:0;position:relative}
.timeline ol::before{content:"";position:absolute;left:15px;top:8px;bottom:8px;width:2px;background:var(--line)}
.step{position:relative;display:grid;grid-template-columns:32px 44px minmax(0,1fr);gap:0 12px;padding:6px 0}
.num{position:relative;z-index:1;justify-self:center;align-self:start;min-width:26px;height:22px;display:grid;place-items:center;font-size:12px;background:var(--bg);border:1.5px solid var(--line-strong);border-radius:11px;color:var(--muted)}
.step.is-selected .num{border-color:var(--accent);background:var(--accent);color:#fff}
.step.is-selected .entry{border-left:2px solid var(--accent);padding-left:10px;margin-left:-12px}
.time{font-size:12px;color:var(--faint);padding-top:3px}
.call{display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}.tool{font-weight:600;font-size:15px}
.args{font-family:var(--mono);font-size:12.5px;color:var(--muted);overflow-wrap:anywhere}
.out{display:flex;gap:6px;align-items:center;font-size:13.5px;color:var(--muted);margin-top:1px}.out svg{width:14px;height:14px;flex:none}
.out-pass{color:var(--ok)}.out-fail,.out-error{color:var(--bad)}
.result{margin:8px 0 4px;padding:10px 12px;background:var(--surface);border:1px solid var(--line);border-radius:var(--r);font-size:12px;line-height:1.5;max-height:240px;overflow:auto;white-space:pre-wrap;color:var(--text)}
aside{display:flex;flex-direction:column;gap:28px}.panel{border-top:1px solid var(--line);padding-top:14px}
.checks{list-style:none;margin:0;padding:0}.check{display:grid;grid-template-columns:16px 168px minmax(0,1fr);gap:8px;padding:5px 0;font-size:14px;align-items:baseline}
.check svg{width:14px;height:14px;align-self:center}.c-pass svg{color:var(--ok)}.c-fail svg{color:var(--bad)}.c-warn svg{color:var(--warn)}.c-skip svg{color:var(--faint)}
.creason{color:var(--muted);font-family:var(--mono);font-size:12px}
.diff{width:100%;border-collapse:collapse;font-size:12px;line-height:1.55;border:1px solid var(--line);border-radius:var(--r)}
.diff td{padding:0 8px;white-space:pre-wrap;vertical-align:top}.diff td:nth-child(-n+2){width:1%;color:var(--faint);text-align:right;user-select:none}
.d-file td{background:var(--surface);color:var(--text);font-weight:500;padding:6px 8px;border-bottom:1px solid var(--line)}
.d-hunk td{color:var(--muted);background:var(--surface)}.diff .d-file td,.diff .d-hunk td{text-align:left;width:auto}.d-add td{background:var(--add)}.d-del td{background:var(--del)}
.pr p{margin:0 0 12px;color:var(--muted);max-width:60ch}.actions{display:flex;gap:10px;flex-wrap:wrap}
.btn{font:500 15px var(--font);padding:7px 14px;border-radius:var(--r);border:1px solid var(--line-strong);background:var(--raised);color:var(--text)}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}
@media (max-width:900px){.grid{grid-template-columns:1fr}.runhead{grid-template-columns:1fr}}
`,
};

// ---- Direction B: Bench Log -----------------------------------------------------------------------
const B = {
  name: "b-bench-log",
  fonts: "https://fonts.googleapis.com/css2?family=Recursive:slnt,wght,CASL,MONO@-15..0,300..800,0..1,0..1&display=swap",
  css: `
:root{color-scheme:light dark;
--bg:#fbfbfa;--surface:#f3f2ef;--raised:#ffffff;--line:#e2e0db;--line-strong:#c9c6bf;--text:#22211f;--muted:#66635d;--faint:#8f8b83;
--accent:#0d716c;--accent-weak:#dcefed;--ok:#3d7a20;--ok-weak:#e6f0dc;--bad:#b13a2f;--bad-weak:#f6e2df;--warn:#a66500;--warn-weak:#f4e8d3;
--add:#e8f1df;--del:#f7e5e1;--font:"Recursive",system-ui,sans-serif;--r:6px}
@media (prefers-color-scheme:dark){:root{
--bg:#1f1e1c;--surface:#272623;--raised:#2e2d29;--line:#3a3834;--line-strong:#504d47;--text:#ebe9e4;--muted:#aaa69d;--faint:#7f7b73;
--accent:#4cbcb3;--accent-weak:#1c3432;--ok:#8fc25c;--ok-weak:#253020;--bad:#ef7366;--bad-weak:#3b2522;--warn:#e3a84a;--warn-weak:#382d1c;
--add:#232e1d;--del:#3a2522}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:400 15px/1.55 var(--font);font-variation-settings:"MONO" 0,"CASL" 0}
.mono,pre,code,.num,.time,.args,.creason,.diff{font-variation-settings:"MONO" 1,"CASL" 0;font-variant-numeric:tabular-nums}
.bar{display:flex;align-items:center;gap:28px;height:52px;padding:0 32px;border-bottom:1px solid var(--line)}
.brand{font-weight:700;font-size:16px;font-variation-settings:"MONO" 0,"CASL" .6}
.bar nav{display:flex;gap:4px;font-size:14px}.bar nav a{padding:6px 10px;border-radius:var(--r);color:var(--muted)}
.bar nav a[aria-current]{background:var(--accent-weak);color:var(--accent);font-weight:600}
main{padding:32px 32px 56px;max-width:1440px;margin:0 auto}
.runhead{display:grid;grid-template-columns:1fr auto;gap:16px 40px;align-items:start}
.crumb{margin:0 0 6px;color:var(--muted);font-size:13px}.crumb a{color:var(--accent)}
h1{margin:0;font-weight:600;font-size:28px;line-height:1.2;max-width:28ch;font-variation-settings:"MONO" 0,"CASL" .25}
.src{margin:6px 0 0;color:var(--muted);font-size:13px}
.verdict{display:flex;flex-direction:column;align-items:flex-start;padding:10px 14px;border-radius:var(--r);background:var(--ok-weak);color:var(--ok)}
.verdict svg{width:20px;height:20px}.verdict span{font-weight:700;font-size:17px;margin-top:2px}.verdict small{color:var(--text);opacity:.75;font-size:13px}
.readouts{grid-column:1/-1;display:grid;grid-template-columns:repeat(6,auto);justify-content:start;gap:4px 36px;margin:4px 0 0;padding:14px 0;border-top:1px solid var(--line);border-bottom:1px solid var(--line)}
dt{font-size:12.5px;color:var(--muted)}dd{margin:0;font-size:16px;font-weight:500;font-variation-settings:"MONO" 1}.of{color:var(--faint)}
.grid{display:grid;grid-template-columns:minmax(0,1.4fr) minmax(0,1fr);gap:48px;margin-top:32px}
h2{font-size:17px;font-weight:650;margin:0 0 14px;font-variation-settings:"MONO" 0,"CASL" .25}
.timeline ol{list-style:none;margin:0;padding:0}
.step{display:grid;grid-template-columns:52px minmax(0,1fr);gap:0 16px;padding:10px 0;border-top:1px solid var(--line)}
.num{display:none}.time{font-size:12.5px;color:var(--faint);padding-top:2px;text-align:right}
.call{display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}
.tool{font-weight:650;font-size:15px}.args{font-size:12.5px;color:var(--muted);overflow-wrap:anywhere}
.out{display:flex;gap:6px;align-items:center;font-size:13.5px;color:var(--muted)}.out svg{width:14px;height:14px}
.out-pass{color:var(--ok)}.out-fail,.out-error{color:var(--bad)}
.step.is-selected{background:linear-gradient(var(--accent-weak),var(--accent-weak)) left/3px 100% no-repeat;padding-left:12px;margin-left:-12px}
.step.is-selected .time{color:var(--accent)}
.result{margin:10px 0 2px;padding:12px 14px;background:var(--surface);border-radius:var(--r);font-size:12.5px;line-height:1.55;max-height:250px;overflow:auto;white-space:pre-wrap}
aside{display:flex;flex-direction:column;gap:36px}
.checks{list-style:none;margin:0;padding:0;border-top:1px solid var(--line)}
.check{display:grid;grid-template-columns:18px minmax(0,1fr);gap:2px 10px;padding:8px 0;border-bottom:1px solid var(--line);font-size:14px}
.check svg{width:15px;height:15px;margin-top:3px}.creason{grid-column:2;color:var(--muted);font-size:12px}
.c-pass svg{color:var(--ok)}.c-fail svg{color:var(--bad)}.c-warn svg{color:var(--warn)}.c-skip svg{color:var(--faint)}
.diff{width:100%;border-collapse:collapse;font-size:12.5px;line-height:1.6;background:var(--surface);border-radius:var(--r);overflow:hidden}
.diff td{padding:0 10px;white-space:pre-wrap;vertical-align:top}.diff td:nth-child(-n+2){width:1%;color:var(--faint);text-align:right}
.d-file td{font-weight:600;padding:8px 10px;color:var(--text)}.d-hunk td{color:var(--muted)}.diff .d-file td,.diff .d-hunk td{text-align:left;width:auto}
.d-add td{background:var(--add)}.d-del td{background:var(--del)}
.pr p{margin:0 0 14px;color:var(--muted);max-width:58ch}.actions{display:flex;gap:10px;flex-wrap:wrap}
.btn{font:600 14px var(--font);padding:8px 14px;border-radius:var(--r);border:1px solid var(--line-strong);background:var(--raised);color:var(--text)}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}
@media (prefers-color-scheme:dark){.btn.primary{color:#0f1f1e}}
@media (max-width:900px){.grid{grid-template-columns:1fr}.runhead{grid-template-columns:1fr}.readouts{grid-template-columns:repeat(3,auto)}}
`,
};

const out = join(here, "out");
mkdirSync(out, { recursive: true });
const browser = await chromium.launch();
for (const dir of [A, B]) {
  const file = join(out, `${dir.name}.html`);
  writeFileSync(file, page(dir), "utf-8");
  for (const scheme of ["light", "dark"]) {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, colorScheme: scheme });
    const p = await ctx.newPage();
    await p.goto("file:///" + file.replace(/\\/g, "/"), { waitUntil: "networkidle" });
    await p.screenshot({ path: join(out, `${dir.name}-${scheme}.png`), fullPage: true });
    await ctx.close();
  }
}
await browser.close();
console.log("written to", out);
