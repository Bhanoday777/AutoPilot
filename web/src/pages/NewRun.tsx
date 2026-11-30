import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { useCases, useCreateRun, useHealth } from "../api/queries";
import type { CreateRun, Provider } from "../api/types";
import { ErrorState, Skeleton } from "../components/States";
import { DEMO, useSettings } from "../config";
import { parseIssueUrl } from "../lib/format";
import { sanitize } from "../lib/sanitize";

type Source = "case" | "issue" | "toy";

export function NewRun() {
  const [params] = useSearchParams();
  const presetCase = params.get("case") ?? "";
  const [source, setSource] = useState<Source>("case");
  const [caseId, setCaseId] = useState(presetCase);
  const [issueUrl, setIssueUrl] = useState("");
  const [provider, setProvider] = useState<"" | Provider>("");
  const [maxSteps, setMaxSteps] = useState(25);
  const [attempts, setAttempts] = useState(1);
  const [touched, setTouched] = useState(false);
  const cases = useCases();
  const health = useHealth();
  const create = useCreateRun();
  const navigate = useNavigate();
  const { hasToken } = useSettings();

  if (DEMO) {
    return (
      <div className="page narrow">
        <h1 className="page-title">New run</h1>
        <p className="muted measure">The demo is read-only. Clone the repository and start the local app to run the agent on a case or a GitHub issue.</p>
        <p><Link to="/runs">See the recorded runs</Link></p>
      </div>
    );
  }

  const issueError = source === "issue" && touched && !parseIssueUrl(issueUrl.trim())
    ? "Use a GitHub issue link like https://github.com/owner/repo/issues/12." : null;
  const caseError = source === "case" && touched && !caseId ? "Pick a case." : null;
  const stepsError = !Number.isInteger(maxSteps) || maxSteps < 1 || maxSteps > 50 ? "Choose between 1 and 50 steps." : null;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if ((source === "issue" && !parseIssueUrl(issueUrl.trim())) || (source === "case" && !caseId) || stepsError) return;
    const body: CreateRun = { max_steps: maxSteps, ...(attempts > 1 ? { attempts } : {}), ...(provider ? { provider } : {}) };
    if (source === "case") body.case_id = caseId;
    else if (source === "issue") body.issue_url = issueUrl.trim();
    else body.local_example = "toy";
    create.mutate(body, { onSuccess: (run) => navigate(`/runs/${encodeURIComponent(run.id)}`) });
  };

  const apiError = create.error instanceof ApiError ? create.error : null;

  return (
    <div className="page narrow">
      <h1 className="page-title">New run</h1>
      <p className="muted measure">
        The agent works in a Docker sandbox, then the verifier checks its fix. You can follow every step live.
      </p>
      {!hasToken ? (
        <div className="callout tone-warn" role="note">
          <p>Starting runs needs the API token from your <code>.env</code> file (<code>AUTOPILOT_API_TOKEN</code>). <Link to="/settings">Add it in Settings</Link>.</p>
        </div>
      ) : null}
      <form className="form" onSubmit={submit} noValidate>
        <fieldset>
          <legend>What should the agent fix?</legend>
          <label className="radio">
            <input type="radio" name="source" checked={source === "case"} onChange={() => setSource("case")} />
            A bug case from the eval set
          </label>
          <label className="radio">
            <input type="radio" name="source" checked={source === "issue"} onChange={() => setSource("issue")} />
            A GitHub issue
          </label>
          <label className="radio">
            <input type="radio" name="source" checked={source === "toy"} onChange={() => setSource("toy")} />
            The toy example (a small median bug, quickest)
          </label>
        </fieldset>

        {source === "case" ? (
          <div className="field">
            <label htmlFor="case">Case</label>
            {cases.isPending ? <Skeleton lines={1} label="Loading cases" />
              : cases.isError ? <ErrorState error={cases.error} onRetry={() => void cases.refetch()} what="cases" />
                : (
                  <select id="case" value={caseId} onChange={(e) => setCaseId(e.target.value)} aria-invalid={!!caseError}
                    aria-describedby={caseError ? "case-error" : undefined}>
                    <option value="">Choose a case</option>
                    {cases.data.map((c) => (
                      <option key={c.id} value={c.id}>{c.id}: {sanitize(c.issue_title).slice(0, 70)}</option>
                    ))}
                  </select>
                )}
            {caseError ? <p className="form-error" id="case-error">{caseError}</p> : null}
          </div>
        ) : null}

        {source === "issue" ? (
          <div className="field">
            <label htmlFor="issue">Issue link</label>
            <input id="issue" type="url" inputMode="url" autoComplete="off" spellCheck={false} placeholder="https://github.com/owner/repo/issues/1"
              value={issueUrl} onChange={(e) => setIssueUrl(e.target.value)} aria-invalid={!!issueError}
              aria-describedby={issueError ? "issue-error issue-help" : "issue-help"} />
            <p className="help" id="issue-help">Only repositories whose owner is in <code>PR_ALLOWED_OWNERS</code> are accepted.</p>
            {issueError ? <p className="form-error" id="issue-error">{issueError}</p> : null}
          </div>
        ) : null}

        <div className="field-row">
          <div className="field">
            <label htmlFor="provider">Model</label>
            <select id="provider" value={provider} onChange={(e) => setProvider(e.target.value as "" | Provider)}>
              <option value="">Automatic (falls back between providers)</option>
              {(health.data?.providers ?? []).map((p) => (
                <option key={p.name} value={p.name}>{p.name}: {p.model}</option>
              ))}
            </select>
          </div>
          <div className="field field-small">
            <label htmlFor="steps">Step limit</label>
            <input id="steps" type="number" min={1} max={50} inputMode="numeric" value={Number.isNaN(maxSteps) ? "" : maxSteps}
              onChange={(e) => setMaxSteps(e.target.valueAsNumber)} aria-invalid={!!stepsError}
              aria-describedby={stepsError ? "steps-error" : undefined} />
            {stepsError ? <p className="form-error" id="steps-error">{stepsError}</p> : null}
          </div>
        </div>

        <div className="field">
          <label htmlFor="attempts">Attempts</label>
          <select id="attempts" value={attempts} onChange={(e) => setAttempts(Number(e.target.value))} aria-describedby="attempts-help">
            <option value={1}>1 (one try)</option>
            <option value={2}>Up to 2</option>
            <option value={3}>Up to 3</option>
          </select>
          <p className="help" id="attempts-help">
            Each extra attempt starts over in a fresh sandbox and can use as many tokens again. Autopilot stops at the
            first fix the verifier passes, and otherwise keeps the attempt that passed the most checks.
          </p>
        </div>

        {apiError ? (
          <p className="form-error" role="alert">
            {apiError.message} {apiError.code === "unauthorized" || apiError.code === "no_token" ? <Link to="/settings">Check the token in Settings</Link> : null}
          </p>
        ) : null}
        <div className="actions">
          <button type="submit" className="btn primary" disabled={create.isPending || !hasToken}>
            {create.isPending ? "Starting…" : "Start run"}
          </button>
        </div>
      </form>
    </div>
  );
}
