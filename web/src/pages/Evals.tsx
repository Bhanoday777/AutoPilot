import { ArrowDown, ArrowUp, Check, Minus, X } from "lucide-react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useCompare, useEval, useEvals } from "../api/queries";
import type { ChangeCode, CompareCase, CompareCategory, EvalCase } from "../api/types";
import { PairedBars, ShareBars } from "../components/Charts";
import { CaseTiles } from "../components/CaseTiles";
import { RunLink } from "../components/RunLink";
import { RunMatrix } from "../components/RunMatrix";
import { Empty, ErrorState, Skeleton } from "../components/States";
import { VerdictBadge } from "../components/VerdictBadge";
import { day, duration, humanize, num, pct } from "../lib/format";
import { sanitize } from "../lib/sanitize";

const DIFFICULTY_ORDER = ["easy", "medium", "hard"];
const byDifficulty = (a: string, b: string) => DIFFICULTY_ORDER.indexOf(a) - DIFFICULTY_ORDER.indexOf(b);

// ---- list ---------------------------------------------------------------------------------------

/** One eval as a section: the headline in big type, then its cases as tiles. */
function EvalSummary({ name }: { name: string }) {
  const ev = useEval(name);
  if (ev.isPending) return <Skeleton lines={4} label={`Loading ${name}`} />;
  if (ev.isError || !ev.data) return null;
  const e = ev.data;
  const models = Object.entries(e.models).map(([p, m]) => `${p} ${m}`).join(", ");
  return (
    <section className="block eval-section" aria-labelledby={`eval-${e.name}`}>
      <div className="eval-head">
        <div>
          <h2 id={`eval-${e.name}`}><Link to={`/evals/${encodeURIComponent(e.name)}`}>{e.name}</Link></h2>
          <p className="muted">{day(e.created)}, {models}, up to {e.max_steps} steps per case.</p>
        </div>
        <p className="big-score" aria-label={`${e.headline.resolved} of ${e.headline.scored} cases resolved`}>
          <span className="big-number">{e.headline.resolved} of {e.headline.scored}</span>
          <span className="big-caption">resolved</span>
        </p>
      </div>
      <CaseTiles cases={e.cases as unknown as EvalCase[]} />
    </section>
  );
}

export function EvalsList() {
  const evals = useEvals();
  const sorted = [...(evals.data ?? [])].sort((a, b) => b.created.localeCompare(a.created));
  const [latest, previous] = sorted;

  return (
    <div className="page">
      <div className="section-head">
        <h1 className="page-title">Evals</h1>
        {latest && previous ? <Link className="btn" to={`/evals/compare?a=${previous.name}&b=${latest.name}`}>Compare {previous.name} and {latest.name}</Link> : null}
      </div>
      <p className="muted measure">Each eval runs the agent on every bug case and lets the verifier judge the fix. Filled tiles are resolved cases; outlined tiles are not.</p>
      {evals.isPending ? <Skeleton lines={4} label="Loading evals" />
        : evals.isError ? <ErrorState error={evals.error} onRetry={() => void evals.refetch()} what="evals" />
          : !sorted.length ? <Empty title="No evals yet">Run <code>autopilot eval</code> to create one.</Empty>
            : sorted.map((e) => <EvalSummary key={e.name} name={e.name} />)}
    </div>
  );
}

// ---- one eval ----------------------------------------------------------------------------------

export function EvalDetail() {
  const { name = "" } = useParams();
  const ev = useEval(name);

  if (ev.isPending) return <div className="page"><Skeleton lines={8} label="Loading the eval" /></div>;
  if (ev.isError) {
    return (
      <div className="page">
        <p className="crumb"><Link to="/evals">Evals</Link> / {name}</p>
        <ErrorState error={ev.error} onRetry={() => void ev.refetch()} what="the eval" />
      </div>
    );
  }
  const e = ev.data;
  const cases = e.cases as unknown as EvalCase[];
  const categories = Object.entries(e.categories).sort((a, b) => b[1] - a[1]);

  return (
    <div className="page">
      <p className="crumb"><Link to="/evals">Evals</Link> / {e.name}</p>
      <div className="eval-head">
        <h1 className="page-title">{e.name}</h1>
        <p className="big-score" aria-label={`${e.headline.resolved} of ${e.headline.scored} cases resolved`}>
          <span className="big-number">{e.headline.resolved} of {e.headline.scored}</span>
          <span className="big-caption">resolved, {pct(e.headline.resolved ?? 0, e.headline.scored ?? 0)}</span>
        </p>
      </div>
      <dl className="readouts">
        <div><dt>Date</dt><dd>{day(e.created)}</dd></div>
        <div><dt>Step limit</dt><dd>{e.max_steps}</dd></div>
        <div><dt>Commit</dt><dd className="mono">{e.autopilot_commit}</dd></div>
        <div><dt>Models</dt><dd>{Object.entries(e.models).map(([p, m]) => `${p} ${m}`).join(", ")}</dd></div>
      </dl>
      <CaseTiles cases={cases} />
      <div className="two-col">
        <ShareBars caption="Resolved by difficulty"
          rows={Object.entries(e.by_difficulty).sort(([a], [b]) => byDifficulty(a, b))
            .map(([k, v]) => ({ label: humanize(k), part: v.resolved ?? 0, whole: v.scored ?? 0 }))} />
        <ShareBars caption="Outcome categories" partLabel="cases"
          rows={categories.map(([k, v]) => ({ label: humanize(k), part: v, whole: cases.length, tone: k === "resolved" ? "ok" : "neutral" }))} />
      </div>
      <h2>Every case</h2>
      <CasesResultTable cases={cases} />
    </div>
  );
}

function CasesResultTable({ cases }: { cases: EvalCase[] }) {
  return (
    <table className="data">
      <thead>
        <tr>
          <th scope="col">Case</th>
          <th scope="col">Difficulty</th>
          <th scope="col">Result</th>
          <th scope="col">Category</th>
          <th scope="col" className="num-col">Steps</th>
          <th scope="col" className="num-col">Tokens</th>
          <th scope="col" className="num-col">Time</th>
          <th scope="col">Run</th>
        </tr>
      </thead>
      <tbody>
        {cases.map((c) => (
          <tr key={c.case_id}>
            <td data-label="Case"><Link className="mono" to={`/cases/${encodeURIComponent(c.case_id)}`}>{c.case_id}</Link></td>
            <td data-label="Difficulty">{humanize(c.difficulty)}</td>
            <td data-label="Result"><VerdictBadge verdict={c.verdict} status="succeeded" /></td>
            <td data-label="Category">{humanize(c.category)}{c.note ? <span className="faint"> ({sanitize(c.note)})</span> : null}</td>
            <td data-label="Steps" className="num-col mono">{c.steps ?? "–"}</td>
            <td data-label="Tokens" className="num-col mono">{num(c.tokens)}</td>
            <td data-label="Time" className="num-col mono">{duration(c.seconds)}</td>
            <td data-label="Run"><span className="run-cell">{c.trace ? <RunMatrix trace={c.trace} budget={25} size="s" /> : null}<RunLink id={c.run_id} /></span></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

// ---- compare -----------------------------------------------------------------------------------

const CHANGE: Record<ChangeCode, { label: string; tone: string; Icon: typeof Check }> = {
  newly_resolved: { label: "Newly resolved", tone: "ok", Icon: ArrowUp },
  regressed: { label: "Regressed", tone: "bad", Icon: ArrowDown },
  still_resolved: { label: "Still resolved", tone: "ok", Icon: Check },
  still_unresolved: { label: "Still unresolved", tone: "neutral", Icon: X },
  excluded: { label: "Excluded", tone: "neutral", Icon: Minus },
  not_run: { label: "Not run", tone: "neutral", Icon: Minus },
};

function ChangeLabel({ code }: { code: ChangeCode }) {
  const c = CHANGE[code] ?? CHANGE.not_run;
  return <span className={`change tone-${c.tone}`}><c.Icon className="icon" aria-hidden="true" strokeWidth={2.25} />{c.label}</span>;
}

export function EvalCompare() {
  const [params, setParams] = useSearchParams();
  const evals = useEvals();
  const names = [...(evals.data ?? [])].sort((x, y) => x.created.localeCompare(y.created)).map((e) => e.name);
  const a = params.get("a") ?? names.at(-2) ?? "";
  const b = params.get("b") ?? names.at(-1) ?? "";
  const cmp = useCompare(a, b);

  const pick = (key: "a" | "b", value: string) => {
    const next = new URLSearchParams(params);
    next.set("a", key === "a" ? value : a);
    next.set("b", key === "b" ? value : b);
    setParams(next, { replace: true });
  };

  const o = cmp.data?.original as { a_resolved: number; a_scored: number; b_resolved: number; b_scored: number } | undefined;
  const held = cmp.data?.held_out as { resolved: number; scored: number } | undefined;
  const cases = (cmp.data?.cases ?? []) as unknown as CompareCase[];
  const heldCases = (cmp.data?.held_out_cases ?? []) as unknown as (EvalCase & { case_id: string })[];
  const categories = (cmp.data?.categories ?? []) as unknown as CompareCategory[];

  return (
    <div className="page">
      <p className="crumb"><Link to="/evals">Evals</Link> / compare</p>
      <h1 className="page-title">Compare evals</h1>
      <form className="filters" aria-label="Evals to compare" onSubmit={(e) => e.preventDefault()}>
        <label>Before
          <select value={a} onChange={(e) => pick("a", e.target.value)}>{names.map((n) => <option key={n}>{n}</option>)}</select>
        </label>
        <label>After
          <select value={b} onChange={(e) => pick("b", e.target.value)}>{names.map((n) => <option key={n}>{n}</option>)}</select>
        </label>
      </form>
      {a && a === b ? <Empty title="Pick two different evals" />
        : cmp.isPending || evals.isPending ? <Skeleton lines={8} label="Loading the comparison" />
          : cmp.isError ? <ErrorState error={cmp.error} onRetry={() => void cmp.refetch()} what="the comparison" />
            : cmp.data ? (
              <>
                {o ? (
                  <p className="eval-headline">
                    Original cases: <span className="mono big">{o.a_resolved}</span> of <span className="mono">{o.a_scored}</span> resolved in {a},
                    {" "}<span className="mono big">{o.b_resolved}</span> of <span className="mono">{o.b_scored}</span> in {b}.
                  </p>
                ) : null}
                {held && held.scored ? (
                  <p className="muted">Held-out cases (new in {b}, never used while changing the agent): <span className="mono">{held.resolved}</span> of <span className="mono">{held.scored}</span> resolved.</p>
                ) : null}
                {cmp.data.notes.length ? (
                  <ul className="notes">{cmp.data.notes.map((n) => <li key={n}>{sanitize(n)}</li>)}</ul>
                ) : null}
                {categories.length ? (
                  <PairedBars caption="Cases per outcome category" aLabel={a} bLabel={b}
                    rows={categories.map((c) => ({ label: humanize(c.category), a: c.a, b: c.b }))} />
                ) : null}
                <h2>Original cases</h2>
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Case</th>
                      <th scope="col">Difficulty</th>
                      <th scope="col">Change</th>
                      <th scope="col">{a}</th>
                      <th scope="col">{b}</th>
                      <th scope="col" className="num-col">Steps</th>
                      <th scope="col" className="num-col">Tokens</th>
                    </tr>
                  </thead>
                  <tbody>
                    {cases.map((c) => (
                      <tr key={c.case_id}>
                        <td data-label="Case"><Link className="mono" to={`/cases/${encodeURIComponent(c.case_id)}`}>{c.case_id}</Link></td>
                        <td data-label="Difficulty">{humanize(c.difficulty)}</td>
                        <td data-label="Change"><ChangeLabel code={c.change} /></td>
                        <td data-label={a}>{c.a ? <span className="side-cell">{c.a.trace ? <RunMatrix trace={c.a.trace} budget={25} size="s" /> : null}<span>{humanize(c.a.category)}</span></span> : <span className="faint">not run</span>}</td>
                        <td data-label={b}>{c.b ? <span className="side-cell">{c.b.trace ? <RunMatrix trace={c.b.trace} budget={25} size="s" /> : null}<span>{humanize(c.b.category)}</span></span> : <span className="faint">not run</span>}</td>
                        <td data-label="Steps" className="num-col mono">{c.a?.steps ?? "–"} → {c.b?.steps ?? "–"}</td>
                        <td data-label="Tokens" className="num-col mono">{num(c.a?.tokens)} → {num(c.b?.tokens)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {heldCases.length ? (
                  <>
                    <h2>Held-out cases</h2>
                    <table className="data">
                      <thead>
                        <tr><th scope="col">Case</th><th scope="col">Difficulty</th><th scope="col">Result</th><th scope="col">Category</th><th scope="col" className="num-col">Steps</th></tr>
                      </thead>
                      <tbody>
                        {heldCases.map((c) => (
                          <tr key={c.case_id}>
                            <td data-label="Case"><Link className="mono" to={`/cases/${encodeURIComponent(c.case_id)}`}>{c.case_id}</Link></td>
                            <td data-label="Difficulty">{humanize(c.difficulty)}</td>
                            <td data-label="Result"><VerdictBadge verdict={c.verdict} status="succeeded" /></td>
                            <td data-label="Category">{humanize(c.category)}</td>
                            <td data-label="Steps" className="num-col mono">{c.steps ?? "–"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </>
                ) : null}
              </>
            ) : null}
    </div>
  );
}
