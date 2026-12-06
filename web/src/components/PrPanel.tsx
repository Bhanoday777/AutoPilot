import { ExternalLink } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../api/client";
import { usePullRequest } from "../api/queries";
import type { Run } from "../api/types";
import { DEMO, useSettings } from "../config";
import { prPanelState } from "../lib/pr";
import { Markdown } from "./Markdown";
import { sanitize } from "../lib/sanitize";

/** Preview (dry run) and open a pull request for a finished issue run. */
export function PrPanel({ run }: { run: Run }) {
  const { hasToken } = useSettings();
  const state = prPanelState(run, { demo: DEMO, hasToken });
  const pr = usePullRequest(run.id);
  const [confirming, setConfirming] = useState(false);

  if (state.kind === "hidden" || state.kind === "demo") return null;

  const preview = pr.data;
  const error = pr.error instanceof ApiError ? pr.error.message : pr.error ? "The request failed." : null;
  const opening = pr.isPending && pr.variables === true;

  return (
    <section className="panel pr-panel" aria-labelledby="pr-heading">
      <h2 id="pr-heading">Pull request</h2>
      {state.kind === "opened" ? (
        <p>
          Opened: <a href={state.url} target="_blank" rel="noreferrer">{state.url.replace("https://github.com/", "")}
            <ExternalLink className="icon icon-inline" aria-hidden="true" /><span className="visually-hidden"> (opens in a new tab)</span></a>
        </p>
      ) : null}
      {state.kind === "waiting" ? <p className="muted">{state.message}</p> : null}
      {state.kind === "needs-token" ? <p className="muted">{state.message} <Link to="/settings">Open settings</Link></p> : null}
      {state.kind === "ready" ? (
        <>
          <p className="muted measure">
            The preview builds the pull request from this run's saved verification. Opening it replays the fix in a fresh
            sandbox and verifies it again, which takes about a minute.
          </p>
          <div className="actions">
            <button type="button" className="btn" disabled={pr.isPending} onClick={() => pr.mutate(false)}>
              {pr.isPending && pr.variables === false ? "Building preview…" : "Preview pull request"}
            </button>
            {state.canOpen && !confirming ? (
              <button type="button" className="btn primary" disabled={pr.isPending} onClick={() => setConfirming(true)}>
                Open pull request
              </button>
            ) : null}
          </div>
          {state.openBlockedReason ? <p className="muted note">{state.openBlockedReason}</p> : null}
          {confirming ? (
            <div className="confirm" role="group" aria-labelledby="pr-confirm">
              <p id="pr-confirm">This pushes a branch and opens a pull request on GitHub. Open it?</p>
              <div className="actions">
                <button type="button" className="btn primary" disabled={pr.isPending}
                  onClick={() => pr.mutate(true, { onSettled: () => setConfirming(false) })}>
                  {opening ? "Replaying and verifying…" : "Yes, open it"}
                </button>
                <button type="button" className="btn" disabled={pr.isPending} onClick={() => setConfirming(false)}>Cancel</button>
              </div>
            </div>
          ) : null}
          {error ? <p className="form-error" role="alert">{error}</p> : null}
          {preview?.opened && preview.url ? (
            <p role="status">Opened <a href={preview.url} target="_blank" rel="noreferrer">{preview.url.replace("https://github.com/", "")}</a></p>
          ) : null}
          {preview && !preview.opened ? (
            <div className="pr-preview" aria-label="Pull request preview">
              <p className="pr-title">{sanitize(preview.title)}</p>
              <p className="mono faint">{sanitize(preview.branch)}</p>
              <div className="pr-body"><Markdown source={preview.body} /></div>
            </div>
          ) : null}
        </>
      ) : null}
    </section>
  );
}
