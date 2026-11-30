import { useWatch } from "../api/queries";
import type { Watch } from "../api/types";
import { dateTime } from "../lib/format";
import { sanitize } from "../lib/sanitize";
import { RunLink } from "./RunLink";
import { Skeleton } from "./States";
import { Check, Clock, ExternalLink, LoaderCircle, Minus, X } from "lucide-react";

type IssueState = Watch["issues"][number]["state"];

const STATE: Record<string, { label: string; tone: string; Icon: typeof Check }> = {
  queued: { label: "Queued", tone: "warn", Icon: Clock },
  running: { label: "Working on it", tone: "warn", Icon: LoaderCircle },
  pr_opened: { label: "PR opened", tone: "ok", Icon: Check },
  ready: { label: "Verified, PR not opened yet", tone: "ok", Icon: Check },
  no_fix: { label: "No verified fix", tone: "bad", Icon: X },
  pr_failed: { label: "Couldn't open the PR", tone: "bad", Icon: X },
  failed: { label: "Failed", tone: "bad", Icon: X },
  cancelled: { label: "Cancelled", tone: "neutral", Icon: Minus },
};

export function issueStateLook(state: IssueState) {
  return STATE[state] ?? { label: state, tone: "neutral", Icon: Minus };
}

/** The repo watcher on the dashboard: what it watches and what it did with each labelled issue. */
export function WatchPanel() {
  const watch = useWatch();
  if (watch.isPending) return <Skeleton lines={2} label="Loading the repo watcher" />;
  if (watch.isError || !watch.data) return null;
  const w = watch.data;

  if (!w.repos.length) {
    return (
      <p className="muted measure">
        Not watching any repositories. Set <code>AUTOPILOT_WATCH=owner/repo</code> in <code>.env</code> and restart: issues
        labelled <code>{w.label}</code> then get a run, a comment and, for verified fixes, a pull request.
      </p>
    );
  }

  return (
    <div className="watch">
      <ul className="watch-repos">
        {w.repos.map((r) => (
          <li key={r.repo}>
            <span className="mono">{r.repo}</span>
            {r.error ? <span className="tone-bad"> {sanitize(r.error)}</span>
              : <span className="muted"> {r.auto_pr ? "opens verified PRs" : "comments only; you open PRs"}</span>}
          </li>
        ))}
      </ul>
      <p className="faint">
        Label <code>{w.label}</code>, checked every {Math.round(w.interval_seconds / 60) || 1} min
        {w.last_poll ? `, last at ${dateTime(w.last_poll)}` : ""}.
      </p>
      {w.issues.length ? (
        <table className="data watch-issues">
          <thead>
            <tr><th scope="col">Issue</th><th scope="col">State</th><th scope="col">Run</th><th scope="col">Pull request</th></tr>
          </thead>
          <tbody>
            {w.issues.map((i) => {
              const look = issueStateLook(i.state);
              return (
                <tr key={i.issue_url}>
                  <td data-label="Issue">
                    <a href={i.issue_url} target="_blank" rel="noreferrer" className="mono">{i.repo}#{i.number}</a>
                    <span className="cell-title">{sanitize(i.title)}</span>
                  </td>
                  <td data-label="State">
                    <span className={`change tone-${look.tone}`} title={i.detail ? sanitize(i.detail) : undefined}>
                      <look.Icon className={i.state === "running" ? "icon spin" : "icon"} aria-hidden="true" strokeWidth={2.25} />
                      {look.label}
                    </span>
                  </td>
                  <td data-label="Run"><RunLink id={i.run_id} /></td>
                  <td data-label="Pull request">
                    {i.pr_url ? (
                      <a href={i.pr_url} target="_blank" rel="noreferrer">{i.pr_url.replace("https://github.com/", "")}
                        <ExternalLink className="icon icon-inline" aria-hidden="true" /><span className="visually-hidden"> (opens GitHub)</span></a>
                    ) : <span className="faint">–</span>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : <p className="muted">No labelled issues yet. Add the <code>{w.label}</code> label to an issue to hand it to Autopilot.</p>}
    </div>
  );
}
