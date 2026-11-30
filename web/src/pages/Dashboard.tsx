import { Check, Minus, X } from "lucide-react";
import { Link } from "react-router-dom";
import { useCompare, useEval, useEvals, useHealth, useRuns, useUsage } from "../api/queries";
import type { Health } from "../api/types";
import { ShareBars } from "../components/Charts";
import { RunsTable } from "../components/RunsTable";
import { Empty, ErrorState, Skeleton } from "../components/States";
import { WatchPanel } from "../components/WatchPanel";
import { DEMO } from "../config";
import { day, humanize, num } from "../lib/format";

function Signal({ ok, label, detail }: { ok: boolean | null; label: string; detail: string }) {
  const Icon = ok === null ? Minus : ok ? Check : X;
  const tone = ok === null ? "neutral" : ok ? "ok" : "bad";
  return (
    <div className={`signal tone-${tone}`}>
      <dt>{label}</dt>
      <dd><Icon className="icon" aria-hidden="true" strokeWidth={2.25} /><span className="visually-hidden">{ok === null ? "" : ok ? "OK: " : "Problem: "}</span>{detail}</dd>
    </div>
  );
}

function SystemStatus({ health }: { health: Health }) {
  const usage = useUsage();
  const budgets = (usage.data?.providers ?? []).filter((p) => p.daily_budget !== null);
  const docker = health.docker as { ok?: boolean; detail?: string };
  const worker = health.worker as { running?: boolean };
  return (
    <dl className="signals">
      <Signal ok={DEMO ? null : !!docker.ok} label="Sandbox" detail={DEMO ? "Not used in the demo" : docker.ok ? "Docker is running" : "Docker isn't running. Start Docker Desktop"} />
      <Signal ok={DEMO ? null : !!worker.running} label="Worker" detail={DEMO ? "Not used in the demo" : worker.running ? "Ready for runs" : "Stopped"} />
      <Signal ok={null} label="Queue" detail={`${health.queue.running ?? 0} running, ${health.queue.queued ?? 0} waiting`} />
      <Signal ok={health.providers.length > 0} label="Models"
        detail={health.providers.length ? health.providers.map((p) => p.name).join(", ") : "No provider keys found"} />
      {budgets.map((p) => (
        <Signal key={p.name} ok={(p.remaining ?? 0) >= 25_000} label={`${p.name} tokens today`}
          detail={`${num(p.remaining)} of ${num(p.daily_budget)} left`} />
      ))}
    </dl>
  );
}

function LatestEval() {
  const evals = useEvals();
  const sorted = [...(evals.data ?? [])].sort((a, b) => a.created.localeCompare(b.created));
  const latest = sorted.at(-1);
  const previous = sorted.at(-2);
  const detail = useEval(latest?.name ?? "");
  const compare = useCompare(previous?.name ?? "", latest?.name ?? "", !!previous && !!latest);

  if (evals.isPending) return <Skeleton lines={4} label="Loading evals" />;
  if (evals.isError) return <ErrorState error={evals.error} onRetry={() => void evals.refetch()} what="evals" />;
  if (!latest) return <Empty title="No evals yet">Run <code>python -m autopilot.cli eval</code> to score the agent on the cases.</Empty>;

  const o = compare.data?.original as { a_resolved: number; a_scored: number; b_resolved: number; b_scored: number } | undefined;
  const held = compare.data?.held_out as { resolved: number; scored: number } | undefined;
  const byDifficulty = detail.data?.by_difficulty ?? {};
  const order = ["easy", "medium", "hard"];

  return (
    <div className="latest-eval">
      <p className="eval-headline">
        {o ? (
          <>
            <span className="mono big">{o.b_resolved}</span> of <span className="mono">{o.b_scored}</span> original cases resolved,
            {o.b_resolved > o.a_resolved ? " up from " : o.b_resolved < o.a_resolved ? " down from " : " same as "}
            <span className="mono">{o.a_resolved}</span> in {previous?.name}.
          </>
        ) : (
          <><span className="mono big">{latest.headline.resolved}</span> of <span className="mono">{latest.headline.scored}</span> cases resolved.</>
        )}
      </p>
      {held && held.scored ? <p className="muted">Held-out cases: <span className="mono">{held.resolved}</span> of <span className="mono">{held.scored}</span> resolved.</p> : null}
      <p className="faint">Eval <span className="mono">{latest.name}</span>, {day(latest.created)}, pass@1.</p>
      {Object.keys(byDifficulty).length ? (
        <ShareBars caption={`By difficulty, ${latest.name} (all scored cases)`}
          rows={Object.entries(byDifficulty).sort(([a], [b]) => order.indexOf(a) - order.indexOf(b))
            .map(([k, v]) => ({ label: humanize(k), part: v.resolved ?? 0, whole: v.scored ?? 0 }))} />
      ) : null}
      <p>
        {previous ? <Link to={`/evals/compare?a=${previous.name}&b=${latest.name}`}>Compare {previous.name} with {latest.name}</Link> : null}
      </p>
    </div>
  );
}

export function Dashboard() {
  const health = useHealth();
  const runs = useRuns({ limit: 6 });

  return (
    <div className="page dashboard">
      <h1 className="page-title">Dashboard</h1>
      <section aria-labelledby="system-heading" className="dash-system">
        <h2 id="system-heading" className="visually-hidden">System</h2>
        {health.isPending ? <Skeleton lines={1} label="Checking the API" />
          : health.isError ? <ErrorState error={health.error} onRetry={() => void health.refetch()} what="the API status" />
            : <SystemStatus health={health.data} />}
      </section>
      {DEMO ? null : (
        <section aria-labelledby="watch-heading" className="dash-watch">
          <h2 id="watch-heading">Watched repositories</h2>
          <WatchPanel />
        </section>
      )}
      <div className="dash-grid">
        <section aria-labelledby="recent-heading">
          <div className="section-head">
            <h2 id="recent-heading">Recent runs</h2>
            <Link to="/runs">All runs</Link>
          </div>
          {runs.isPending ? <Skeleton lines={6} label="Loading runs" />
            : runs.isError ? <ErrorState error={runs.error} onRetry={() => void runs.refetch()} what="runs" />
              : runs.data.items.length ? <RunsTable runs={runs.data.items} compact />
                : (
                  <Empty title="No runs yet">
                    {DEMO ? null : <p><Link to="/runs/new">Start a run</Link> on a case, a GitHub issue or the toy example.</p>}
                  </Empty>
                )}
        </section>
        <section aria-labelledby="eval-heading">
          <div className="section-head">
            <h2 id="eval-heading">Latest eval</h2>
            <Link to="/evals">All evals</Link>
          </div>
          <LatestEval />
        </section>
      </div>
    </div>
  );
}
