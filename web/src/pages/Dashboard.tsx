import { Check, Minus, RotateCcw, X } from "lucide-react";
import { Link } from "react-router-dom";
import { useEval, useEvals, useHealth, useRuns, useSteps, useUsage, useVerification } from "../api/queries";
import type { EvalCase, Health, Run } from "../api/types";
import { CaseTiles } from "../components/CaseTiles";
import { ProofPanel, type ProofData } from "../components/ProofPanel";
import { runTitle, RunsTable } from "../components/RunsTable";
import { Empty, ErrorState, Skeleton } from "../components/States";
import { TestGrid, type GridMode } from "../components/TestGrid";
import { WatchPanel } from "../components/WatchPanel";
import { DEMO, useSettings } from "../config";
import { day, num } from "../lib/format";
import { failureSummary, milestones, suiteSummary } from "../lib/story";
import { useProofSequence } from "../lib/useProofSequence";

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
      <Signal ok={!!docker.ok} label="Sandbox" detail={docker.ok ? "Docker is running" : "Docker isn't running. Start Docker Desktop"} />
      <Signal ok={!!worker.running} label="Worker" detail={worker.running ? "Ready for runs" : "Stopped"} />
      <Signal ok={null} label="Queue" detail={(health.queue.running ?? 0) + (health.queue.queued ?? 0) === 0 ? "Queue is empty" : `${health.queue.running ?? 0} running, ${health.queue.queued ?? 0} waiting`} />
      <Signal ok={health.providers.length > 0} label="Models"
        detail={health.providers.length ? health.providers.map((p) => p.name).join(", ") : "No provider keys found"} />
      {budgets.map((p) => (
        <Signal key={p.name} ok={(p.remaining ?? 0) >= 25_000} label={`${p.name} tokens today`}
          detail={`${num(p.remaining)} of ${num(p.daily_budget)} left`} />
      ))}
    </dl>
  );
}

/** The hero: the headline, the test grid behind the right half, and a proof panel from the latest verified run. */
function Hero({ runs }: { runs: Run[] | undefined }) {
  const { background } = useSettings();
  const proofRun = runs?.find((r) => r.verdict === "verified" && r.status === "succeeded") ?? null;
  const steps = useSteps(proofRun?.id ?? "", !!proofRun);
  const verification = useVerification(proofRun?.id ?? "", !!proofRun);
  const ready = !!proofRun && !!steps.data && !!verification.data;
  const seq = useProofSequence(background && ready);

  const proof: ProofData | null = ready
    ? (() => {
      const m = milestones(steps.data!);
      const checks = verification.data!.checks;
      return {
        beforeDetail: failureSummary(m.failure),
        afterDetail: m.suitePasses ? suiteSummary(m.suiteResult) : "the new test passes",
        verdict: proofRun!.verdict,
        passedChecks: checks.filter((c) => c.status === "pass").length,
        scoredChecks: checks.filter((c) => c.status !== "skip").length,
      };
    })()
    : null;

  const mode: GridMode = !ready ? "idle" : seq.still ? "done" : "play";

  return (
    <section className="hero" aria-labelledby="hero-title">
      {background ? (
        <div className="hero-grid">
          <TestGrid key={seq.playId} mode={mode} paused={seq.paused} phase={seq.phase} />
        </div>
      ) : null}
      <div className="hero-copy">
        <h1 id="hero-title">Bug report in. Proven fix out.</h1>
        <p className="hero-lead">
          Autopilot turns a GitHub issue into a pull request, but only after a separate verifier has proved the fix: a new test that
          fails before it and passes after it, with the rest of the suite still green.
        </p>
        <div className="actions">
          {background && ready && !seq.still ? (
            <button type="button" className="btn primary" onClick={seq.replay}><RotateCcw className="icon" aria-hidden="true" />Replay the proof</button>
          ) : null}
          <Link className={`btn${background && ready && !seq.still ? "" : " primary"}`} to={DEMO ? "/runs" : "/runs/new"}>{DEMO ? "Browse the runs" : "Start a run"}</Link>
        </div>
      </div>
      <div className="hero-proof">
        {proofRun && proof ? (
          <article className="proof-card" aria-label="Proof from the latest verified run">
            <p className="proof-card-title">{runTitle(proofRun)}</p>
            <ProofPanel proof={proof} phase={seq.phase} compact />
            <Link className="proof-card-link" to={`/runs/${encodeURIComponent(proofRun.id)}`}>See the whole run</Link>
          </article>
        ) : runs && !proofRun ? (
          <div className="proof-card">
            <p className="proof-card-title">No verified fix yet</p>
            <p className="muted">Start a run on a case or a GitHub issue. Its proof appears here once the verifier passes it.</p>
          </div>
        ) : (
          <div className="proof-card" aria-hidden="true"><div className="sk sk-line" /><div className="sk sk-panel" /></div>
        )}
      </div>
    </section>
  );
}

/** Runs that need the operator: still going, or verified issue fixes whose PR isn't open yet. */
function NeedsYou({ runs }: { runs: Run[] }) {
  const active = runs.filter((r) => r.status === "running" || r.status === "queued");
  const ready = runs.filter((r) => r.source_type === "issue_url" && r.verdict === "verified" && r.status === "succeeded" && !r.pr_url);
  const items = [...active, ...ready];
  return (
    <section aria-labelledby="needs-heading" className="block">
      <h2 id="needs-heading">Needs you</h2>
      {items.length ? <RunsTable runs={items} compact />
        : <p className="muted">Nothing is running and no verified fix is waiting for a pull request.</p>}
    </section>
  );
}

/** How a fix gets proven, said once, in the dark pine band. Every line is something the code does. */
function HowItWorks() {
  const steps = [
    ["Reproduce", "Autopilot writes a test from the issue and checks that it fails on the current code."],
    ["Fix", "It changes the source until that test passes, in a sandbox that holds nothing else."],
    ["Verify", "A separate verifier runs the new test, the whole suite and, for eval cases, the project's own hidden tests."],
    ["Open a pull request", "Only a verified fix can become a pull request, and it is replayed and checked again before it is pushed."],
  ];
  return (
    <section className="band" aria-labelledby="how-heading">
      <h2 id="how-heading">A fix only counts when the tests say so.</h2>
      <p className="band-lead">The agent proposes. A separate verifier disposes.</p>
      <ol className="how-steps">
        {steps.map(([title, text]) => (
          <li key={title}>
            <h3>{title}</h3>
            <p>{text}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** The latest eval that scored a real set of cases, as a headline and a grid of tiles. */
function EvalSection() {
  const evals = useEvals();
  const sorted = [...(evals.data ?? [])].sort((a, b) => b.created.localeCompare(a.created));
  const chosen = sorted.find((e) => (e.headline.scored ?? 0) >= 9) ?? sorted[0];
  const detail = useEval(chosen?.name ?? "");

  if (evals.isPending) return <Skeleton lines={5} label="Loading evals" />;
  if (evals.isError) return <ErrorState error={evals.error} onRetry={() => void evals.refetch()} what="evals" />;
  if (!chosen) return <Empty title="No evals yet">Run <code>autopilot eval</code> to score the agent on the bug cases.</Empty>;
  const previous = sorted[sorted.indexOf(chosen) + 1];

  return (
    <section className="block eval-block" aria-labelledby="eval-heading">
      <div className="eval-head">
        <div>
          <h2 id="eval-heading">Tested on real bugs, scored honestly.</h2>
          <p className="muted measure">
            Each bug case is a real issue from an open-source Python library. Autopilot gets one attempt, and the project&apos;s own hidden tests decide.
            {" "}The {chosen.name} eval ran on {day(chosen.created)}.
          </p>
        </div>
        <p className="big-score" aria-label={`${chosen.headline.resolved} of ${chosen.headline.scored} cases resolved`}>
          <span className="big-number">{chosen.headline.resolved} of {chosen.headline.scored}</span>
          <span className="big-caption">resolved</span>
        </p>
      </div>
      {detail.data ? <CaseTiles cases={detail.data.cases as unknown as EvalCase[]} /> : <Skeleton lines={3} label="Loading cases" />}
      <p className="eval-links">
        <Link to={`/evals/${encodeURIComponent(chosen.name)}`}>See every case</Link>
        {previous ? <Link to={`/evals/compare?a=${previous.name}&b=${chosen.name}`}>Compare {previous.name} with {chosen.name}</Link> : null}
      </p>
    </section>
  );
}

export function Dashboard() {
  const health = useHealth();
  const runs = useRuns({ limit: 30 });
  const recent = runs.data?.items.slice(0, 5) ?? [];

  return (
    <div className="page overview">
      <Hero runs={runs.data?.items} />

      {DEMO ? null : (
        <section aria-labelledby="system-heading" className="block">
          <h2 id="system-heading" className="visually-hidden">System</h2>
          {health.isPending ? <Skeleton lines={1} label="Checking the API" />
            : health.isError ? <ErrorState error={health.error} onRetry={() => void health.refetch()} what="the API status" />
              : <SystemStatus health={health.data} />}
        </section>
      )}

      {DEMO || !runs.data ? null : <NeedsYou runs={runs.data.items} />}

      <section aria-labelledby="recent-heading" className="block">
        <div className="section-head">
          <h2 id="recent-heading">Recent runs</h2>
          <Link to="/runs">All runs</Link>
        </div>
        {runs.isPending ? <Skeleton lines={6} label="Loading runs" />
          : runs.isError ? <ErrorState error={runs.error} onRetry={() => void runs.refetch()} what="runs" />
            : recent.length ? <RunsTable runs={recent} compact />
              : (
                <Empty title="No runs yet">
                  {DEMO ? null : <p><Link to="/runs/new">Start a run</Link> on a case, a GitHub issue or the toy example.</p>}
                </Empty>
              )}
      </section>

      <HowItWorks />
      <EvalSection />

      {DEMO ? null : (
        <section aria-labelledby="watch-heading" className="block">
          <h2 id="watch-heading">Watched repositories</h2>
          <WatchPanel />
        </section>
      )}
    </div>
  );
}
