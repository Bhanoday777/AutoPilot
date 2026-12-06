import { ExternalLink, Pause, Play, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { useCancelRun, useCase, useDiff, useRun, useSteps, useVerification } from "../api/queries";
import { isTerminal, type Run } from "../api/types";
import { DiffView } from "../components/DiffView";
import { PrPanel } from "../components/PrPanel";
import { ProofPanel, VerifierChecklist, type ProofData } from "../components/ProofPanel";
import { RunMatrix } from "../components/RunMatrix";
import { runTitle } from "../components/RunsTable";
import { ErrorState, Skeleton } from "../components/States";
import { Timeline } from "../components/Timeline";
import { VerdictBadge } from "../components/VerdictBadge";
import { DEMO, useSettings } from "../config";
import { parseDiff } from "../lib/diff";
import { dateTime, duration, num, sourceLabel } from "../lib/format";
import { sanitize } from "../lib/sanitize";
import { outcome, toolLabel } from "../lib/steps";
import { failureSummary, keptAttemptSteps, milestones, outcomeSentence, suiteSummary, traceOf } from "../lib/story";
import type { TimelineStep } from "../lib/stream";
import { useNow } from "../lib/useNow";
import { useRunStream } from "../lib/useRunStream";

const SPEEDS = [1, 2, 4] as const;

/** Test files (the agent's repro test is part of the proof, not of the fix). */
const isTestPath = (path: string): boolean => /(^|\/)tests?\//.test(path) || /(^|\/)test_[^/]*\.py$/.test(path);

function RunTitle({ run }: { run: Run }) {
  const caseQuery = useCase(run.source_type === "case" && !run.title ? run.source : "");
  if (!run.title && caseQuery.data) return <>{sanitize(caseQuery.data.issue_title)}</>;
  return <>{runTitle(run)}</>;
}

function SourceLine({ run }: { run: Run }) {
  if (run.source_type === "issue_url") {
    return (
      <a href={run.source} target="_blank" rel="noreferrer">
        {sourceLabel(run)}<ExternalLink className="icon icon-inline" aria-hidden="true" />
        <span className="visually-hidden"> (opens GitHub in a new tab)</span>
      </a>
    );
  }
  if (run.source_type === "case") return <Link to={`/cases/${encodeURIComponent(run.source)}`}>Case {run.source}</Link>;
  return <span>The toy example</span>;
}

export function RunPage() {
  const { id = "" } = useParams();
  const runQuery = useRun(id);

  if (runQuery.isPending) return <RunSkeleton />;
  if (runQuery.isError) {
    const notFound = runQuery.error instanceof ApiError && runQuery.error.status === 404;
    return (
      <div className="page">
        {notFound ? (
          <div className="empty">
            <p className="empty-title">{DEMO ? "This run isn't part of the demo" : "No run with this id"}</p>
            <p><Link to="/runs">See all runs</Link></p>
          </div>
        ) : <ErrorState error={runQuery.error} onRetry={() => void runQuery.refetch()} what="the run" />}
      </div>
    );
  }
  return <RunView key={id} run={runQuery.data} />;
}

/** The run page's shape while it loads: header, matrix, then the two columns. */
function RunSkeleton() {
  return (
    <div className="page run-page" role="status" aria-live="polite">
      <span className="visually-hidden">Loading the run…</span>
      <div className="sk sk-title" />
      <div className="sk sk-line" style={{ width: "40%" }} />
      <div className="sk sk-matrix" />
      <div className="run-cols">
        <div className="sk-col">{Array.from({ length: 7 }, (_, i) => <div key={i} className="sk sk-row" />)}</div>
        <div className="sk-col"><div className="sk sk-panel" /><div className="sk sk-panel tall" /></div>
      </div>
    </div>
  );
}

function RunView({ run }: { run: Run }) {
  // Decide once, on first load: a run that isn't finished is followed live; a finished one is replayed.
  const [live] = useState(() => !DEMO && !isTerminal(run.status));
  const stream = useRunStream(run.id, live);
  const finished = isTerminal(run.status);
  const fetched = useSteps(run.id, !live);
  const diff = useDiff(run.id, finished);
  const verification = useVerification(run.id, finished);
  const cancel = useCancelRun(run.id);
  const { hasToken } = useSettings();

  const steps: TimelineStep[] = useMemo(
    () => (live ? stream.steps : (fetched.data ?? []).map((s, i) => ({ ...s, key: `p${i}` }))),
    [live, stream.steps, fetched.data],
  );

  // While live, the stream's status events are newer than the fetched run.
  const status = !finished && stream.status ? stream.status.status : run.status;
  const verdict = finished ? run.verdict : (stream.status?.verdict ?? run.verdict);
  const cancelRequested = run.cancel_requested || !!stream.status?.cancel_requested;
  const running = status === "running";
  const now = useNow(running);
  const elapsed = running && run.started_at ? (now - new Date(run.started_at).getTime()) / 1000 : run.elapsed_seconds;
  const startedAt = run.started_at ?? steps[0]?.timestamp ?? null;

  // ---- selection, expansion, replay -----------------------------------------------------------
  const [params, setParams] = useSearchParams();
  const fromUrl = Number(params.get("step"));
  const [selected, setSelected] = useState<number | null>(Number.isInteger(fromUrl) && fromUrl > 0 ? fromUrl : null);
  // A deep link (?step=N) opens that step by default; `flipped` holds steps the user opened or closed.
  const [deepLink] = useState(selected);
  const [flipped, setFlipped] = useState<ReadonlySet<string>>(new Set());
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]>(1);
  const [follow, setFollow] = useState(true);

  const select = useCallback((position: number) => setSelected(position), []);
  // a stable handler, so the memoized timeline rows don't all re-render when one step is selected
  const pickStep = useCallback((position: number) => {
    setFollow(false);
    select(position);
  }, [select]);
  const selectedRef = useRef(selected);

  // Keep ?step= in step with the selection, so a copied link keeps its place.
  useEffect(() => {
    selectedRef.current = selected;
    if (selected === null || playing) return;
    setParams((p) => {
      if (p.get("step") === String(selected)) return p;
      const next = new URLSearchParams(p);
      next.set("step", String(selected));
      return next;
    }, { replace: true });
  }, [selected, playing, setParams]);

  const toggle = useCallback((key: string) => {
    setFlipped((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }, []);

  const deepKey = deepLink ? steps[Math.min(deepLink, steps.length) - 1]?.key : undefined;
  const expanded = useMemo(() => {
    if (!deepKey) return flipped;
    const open = new Set(flipped);
    if (open.has(deepKey)) open.delete(deepKey);
    else open.add(deepKey);
    return open;
  }, [flipped, deepKey]);

  // Keyboard: j / k move, o opens or closes the selected step.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target instanceof Element ? e.target : null;
      if (e.metaKey || e.ctrlKey || e.altKey || target?.closest("input, textarea, select, [contenteditable]")) return;
      if (!steps.length) return;
      if (e.key === "j" || e.key === "k") {
        e.preventDefault();
        setPlaying(false);
        setFollow(false);
        // Functional update: several presses within one frame (key repeat) each move one step.
        const delta = e.key === "j" ? 1 : -1;
        setSelected((cur) => Math.max(1, Math.min(steps.length, (cur ?? 0) + delta)));
      } else if (e.key === "o" && selectedRef.current) {
        const step = steps[selectedRef.current - 1];
        if (step) toggle(step.key);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [steps, toggle]);

  // Play mode re-enacts the run one step at a time.
  useEffect(() => {
    if (!playing) return;
    const t = setInterval(() => {
      setSelected((cur) => {
        const next = (cur ?? 0) + 1;
        if (next > steps.length) {
          setPlaying(false);
          return cur;
        }
        return next;
      });
    }, 1100 / speed);
    return () => clearInterval(t);
  }, [playing, speed, steps.length]);

  const visible = playing && selected ? steps.slice(0, selected) : steps;

  // ---- polite announcements for new live steps -------------------------------------------------
  const latest = live ? steps.at(-1) : undefined;
  const announcement = latest ? `Step ${steps.length}: ${toolLabel(latest)}. ${outcome(latest).text}` : "";

  const waitingLabel = live && !stream.end && !finished
    ? status === "queued" ? (stream.status?.waiting ?? run.waiting ?? "Waiting in the queue…")
      : cancelRequested ? "Stopping after this step…"
        : status === "running" ? `Working on step ${steps.length + 1}…` : undefined
    : undefined;

  // ---- the proof ----------------------------------------------------------------------------------
  const verificationData = verification.data ?? null;
  const keptAttempt = finished && (run.attempts ?? 1) > 1 ? run.attempt : null;
  const attemptSteps = useMemo(() => keptAttemptSteps(steps, keptAttempt), [steps, keptAttempt]);
  const story = useMemo(() => milestones(attemptSteps), [attemptSteps]);
  // The matrix fills in step by step: with the live stream, and in step with the replay.
  const trace = visible.length ? traceOf(visible) : (run.trace ?? "");
  const files = useMemo(() => parseDiff(diff.data?.diff ?? ""), [diff.data]);
  const shown = { ...run, status, verdict, steps: live ? steps.length : run.steps, elapsed_seconds: elapsed };
  const sentence = outcomeSentence(shown, steps.length || finished ? story : null, verificationData);
  const passed = verificationData?.checks.filter((c) => c.status === "pass").length ?? 0;
  const scored = verificationData?.checks.filter((c) => c.status !== "skip").length ?? 0;
  const sourceChanged = files.some((f) => !isTestPath(f.path));
  const proof: ProofData = {
    beforeDetail: failureSummary(story.failure),
    afterDetail: story.suitePasses ? suiteSummary(story.suiteResult) : story.testPasses ? "the new test passes" : "",
    verdict,
    passedChecks: passed,
    scoredChecks: scored,
  };

  const startReplay = () => {
    setFollow(false);
    setSelected(1);
    setPlaying(true);
    document.getElementById("steps-heading")?.scrollIntoView({ block: "start" });
  };

  return (
    <div className="page run-page">
      <header className="run-head">
        <div className="run-head-main">
          <h1 id="run-title"><RunTitle run={run} /></h1>
          <p className="run-meta">
            <SourceLine run={run} />
            <span>Run <span className="mono">{run.id}</span></span>
            {run.provider ? <span>{run.provider}</span> : null}
            <span>{dateTime(run.queued_at)}</span>
          </p>
        </div>
        <div className="run-head-side">
          <VerdictBadge large verdict={verdict} status={status}
            detail={verificationData && scored ? `${passed} of ${scored} checks` : running ? `${steps.length} step${steps.length === 1 ? "" : "s"} so far` : undefined} />
          <div className="actions">
            {!live && steps.length > 1 ? (
              <button type="button" className="btn btn-small" onClick={startReplay}><Play className="icon" aria-hidden="true" />Replay the run</button>
            ) : null}
            {run.pr_url ? (
              <a className="btn btn-small" href={run.pr_url} target="_blank" rel="noreferrer">
                View the pull request<ExternalLink className="icon icon-inline" aria-hidden="true" />
                <span className="visually-hidden"> (opens GitHub in a new tab)</span>
              </a>
            ) : null}
            {!finished && !DEMO ? (
              <button type="button" className="btn btn-small" disabled={cancelRequested || cancel.isPending || !hasToken}
                title={hasToken ? undefined : "Add your API token in Settings to cancel runs"} onClick={() => cancel.mutate()}>
                {cancelRequested ? "Stopping…" : "Cancel run"}
              </button>
            ) : null}
          </div>
        </div>
      </header>
      {cancel.error ? <p className="form-error" role="alert">{(cancel.error as Error).message}</p> : null}

      <p className="run-lead">{sentence}</p>

      <section className="matrix-band" aria-label="The run at a glance">
        <RunMatrix trace={trace} budget={run.max_steps} size="xl" live={running} scale selected={playing ? selected : null} />
        <dl className="facts">
          <div><dt>steps</dt><dd>{live ? steps.length : run.steps} of {run.max_steps}</dd></div>
          <div><dt>time</dt><dd>{duration(elapsed)}</dd></div>
          <div><dt>tokens</dt><dd>{num(run.prompt_tokens + run.completion_tokens)}</dd></div>
          <div><dt>model calls</dt><dd>{num(run.llm_calls)}</dd></div>
          {(run.attempts ?? 1) > 1 ? (
            <div><dt>attempt</dt><dd>{stream.status?.attempt ?? run.attempt} of {run.attempts}</dd></div>
          ) : null}
        </dl>
      </section>

      {run.error ? (
        <div className="callout tone-bad" role="note">
          <p className="callout-title">The run stopped with an error</p>
          <p className="mono">{sanitize(run.error)}</p>
        </div>
      ) : null}

      <div className="run-cols">
        <section className="agent-col" aria-labelledby="steps-heading">
          <div className="col-head">
            <h2 id="steps-heading">What the agent did</h2>
            {live && !stream.end ? (
              <label className="check-toggle">
                <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} /> Follow the latest step
              </label>
            ) : null}
            {!live && steps.length > 1 ? (
              <div className="replay-controls" role="group" aria-label="Replay">
                <button type="button" className="btn btn-small" onClick={() => {
                  if (!playing && (selected ?? 0) >= steps.length) setSelected(1);
                  setPlaying((p) => !p);
                }}>
                  {playing ? <Pause className="icon" aria-hidden="true" /> : <Play className="icon" aria-hidden="true" />}
                  {playing ? "Pause" : "Play"}
                </button>
                <button type="button" className="btn btn-small" aria-label="Replay from the first step" onClick={() => {
                  setSelected(1);
                  setPlaying(true);
                }}>
                  <RotateCcw className="icon" aria-hidden="true" />
                </button>
                <label className="speed">
                  <span className="visually-hidden">Replay speed</span>
                  <select value={speed} onChange={(e) => setSpeed(Number(e.target.value) as (typeof SPEEDS)[number])}>
                    {SPEEDS.map((s) => <option key={s} value={s}>{s}×</option>)}
                  </select>
                </label>
              </div>
            ) : null}
          </div>
          {!live && steps.length > 1 ? (
            <p className="hint">Press <kbd>j</kbd> and <kbd>k</kbd> to move between steps and <kbd>o</kbd> to open one. A link to a step keeps its place.</p>
          ) : null}
          {live && stream.connection === "reconnecting" ? (
            <p className="callout tone-warn" role="status">Lost the live connection. Reconnecting…</p>
          ) : null}
          {!live && fetched.isPending ? <Skeleton lines={8} label="Loading steps" /> : null}
          {!live && fetched.isError ? <ErrorState error={fetched.error} onRetry={() => void fetched.refetch()} what="the steps" /> : null}
          {live && !steps.length && !waitingLabel && !stream.end ? <Skeleton lines={4} label="Connecting to the run" /> : null}
          {(steps.length || waitingLabel) ? (
            <Timeline steps={visible} startedAt={startedAt} selected={selected} expanded={expanded}
              onSelect={pickStep}
              onToggle={toggle} live={live && !stream.end} waitingLabel={waitingLabel} follow={live && follow}
              attempts={run.attempts ?? 1} keptAttempt={keptAttempt} />
          ) : null}
          {!live && fetched.data && !fetched.data.length ? <p className="faint">This run has no recorded steps.</p> : null}
          <div className="visually-hidden" aria-live="polite" aria-atomic="true">{announcement}</div>
        </section>

        <aside className="proof-col" aria-labelledby="proof-heading">
          <h2 id="proof-heading">The proof</h2>
          <ProofPanel proof={proof} finished={finished} />

          <section className="card" aria-labelledby="verifier-heading">
            <h3 id="verifier-heading">Verifier checks</h3>
            {!finished ? <p className="muted">The verifier runs when the agent finishes.</p>
              : verification.isPending ? <Skeleton lines={5} label="Loading the verification" />
                : verification.isError ? <ErrorState error={verification.error} onRetry={() => void verification.refetch()} what="the verification" />
                  : verificationData ? <VerifierChecklist checks={verificationData.checks} />
                    : <p className="muted">No verification was saved for this run.</p>}
          </section>

          <section className="diff-card" aria-labelledby="diff-heading">
            <h3 id="diff-heading">The fix</h3>
            {!finished ? <p className="diff-empty">The change appears when the run finishes.</p>
              : diff.isPending ? <Skeleton lines={5} label="Loading the diff" />
                : diff.isError ? <ErrorState error={diff.error} onRetry={() => void diff.refetch()} what="the diff" />
                  : diff.data?.diff && sourceChanged ? <DiffView diff={diff.data.diff} exclude={isTestPath} />
                    : <p className="diff-empty">The agent did not change any source file.</p>}
          </section>

          <PrPanel run={{ ...run, status, verdict }} />
        </aside>
      </div>
    </div>
  );
}
