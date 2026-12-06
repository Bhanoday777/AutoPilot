import { Link } from "react-router-dom";
import { useDemoRuns } from "../api/queries";
import type { Run } from "../api/types";
import { DEMO } from "../config";
import { dateTime, parseIssueUrl, sourceLabel } from "../lib/format";
import { sanitize } from "../lib/sanitize";
import { listLine } from "../lib/story";
import { RunMatrix } from "./RunMatrix";
import { VerdictBadge } from "./VerdictBadge";

/** A run's human name: the issue or case title when known, else what it was run on. */
export function runTitle(run: Pick<Run, "title" | "source_type" | "source">): string {
  if (run.title) return sanitize(run.title);
  if (run.source_type === "issue_url") {
    const ref = parseIssueUrl(run.source);
    return ref ? `${ref.repo} issue #${ref.number}` : run.source;
  }
  if (run.source_type === "local") return run.source === "toy" ? "Toy example: the median bug" : run.source;
  return run.source;
}

/** Runs as a feed: title, outcome, where it came from, and the step ribbon. */
export function RunsTable({ runs, compact = false }: { runs: Run[]; compact?: boolean }) {
  const manifest = useDemoRuns();
  return (
    <ul className={`run-feed${compact ? " is-compact" : ""}`}>
      {runs.map((r) => {
        const linked = !DEMO || manifest.data?.has(r.id);
        const title = runTitle(r);
        return (
          <li key={r.id} className="run-row">
            <div className="run-row-main">
              <p className="run-row-title">
                {linked ? <Link to={`/runs/${encodeURIComponent(r.id)}`}>{title}</Link> : <span>{title}</span>}
              </p>
              <p className="run-row-outcome">
                <VerdictBadge verdict={r.verdict} status={r.status} />
                <span>{listLine(r)}</span>
              </p>
              <p className="run-row-meta">
                <span className="mono">{sourceLabel(r)}</span>
                <span>{dateTime(r.queued_at)}</span>
                {compact ? null : <span className="mono">{r.id}</span>}
              </p>
            </div>
            <div className="run-row-ribbon">
              <RunMatrix trace={r.trace ?? ""} budget={r.max_steps} size="s" live={r.status === "running"} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}
