import type { Run } from "../api/types";
import { dateTime, duration, num, sourceLabel } from "../lib/format";
import { sanitize } from "../lib/sanitize";
import { RunLink } from "./RunLink";
import { VerdictBadge } from "./VerdictBadge";

/** Runs as a table; below 640px each row stacks into a labelled block (see .data in app.css). */
export function RunsTable({ runs, compact = false }: { runs: Run[]; compact?: boolean }) {
  return (
    <table className="data runs-table">
      <thead>
        <tr>
          <th scope="col">Run</th>
          <th scope="col">Source</th>
          <th scope="col">Result</th>
          <th scope="col" className="num-col">Steps</th>
          {compact ? null : <th scope="col" className="num-col">Tokens</th>}
          <th scope="col" className="num-col">Elapsed</th>
          {compact ? null : <th scope="col">Queued</th>}
        </tr>
      </thead>
      <tbody>
        {runs.map((r) => (
          <tr key={r.id}>
            <td data-label="Run"><RunLink id={r.id} /></td>
            <td data-label="Source" className="cell-source">
              {sourceLabel(r)}
              {r.title ? <span className="cell-title">{sanitize(r.title)}</span> : null}
            </td>
            <td data-label="Result"><VerdictBadge verdict={r.verdict} status={r.status} /></td>
            <td data-label="Steps" className="num-col mono">{r.steps}<span className="faint">/{r.max_steps}</span></td>
            {compact ? null : <td data-label="Tokens" className="num-col mono">{num(r.prompt_tokens + r.completion_tokens)}</td>}
            <td data-label="Elapsed" className="num-col mono">{duration(r.elapsed_seconds)}</td>
            {compact ? null : <td data-label="Queued" className="mono">{dateTime(r.queued_at)}</td>}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
