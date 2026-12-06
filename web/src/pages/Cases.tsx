import { useState } from "react";
import { ExternalLink } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { useCase, useCases } from "../api/queries";
import type { CaseResult } from "../api/types";
import { RunLink } from "../components/RunLink";
import { RunMatrix } from "../components/RunMatrix";
import { Empty, ErrorState, Skeleton } from "../components/States";
import { VerdictBadge } from "../components/VerdictBadge";
import { Markdown } from "../components/Markdown";
import { DEMO } from "../config";
import { humanize, num, shortRepo } from "../lib/format";
import { sanitize } from "../lib/sanitize";

export function CasesList() {
  const cases = useCases();
  return (
    <div className="page">
      <h1 className="page-title">Cases</h1>
      <p className="muted measure">Real bugs from open-source Python projects, each with the upstream fix's tests kept hidden from the agent.</p>
      {cases.isPending ? <Skeleton lines={10} label="Loading cases" />
        : cases.isError ? <ErrorState error={cases.error} onRetry={() => void cases.refetch()} what="cases" />
          : !cases.data.length ? <Empty title="No cases found">Add case folders under <code>cases/</code>.</Empty>
            : (
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Case</th>
                    <th scope="col">Issue</th>
                    <th scope="col">Difficulty</th>
                    <th scope="col">Results</th>
                  </tr>
                </thead>
                <tbody>
                  {cases.data.map((c) => (
                    <tr key={c.id}>
                      <td data-label="Case"><Link className="mono" to={`/cases/${encodeURIComponent(c.id)}`}>{c.id}</Link></td>
                      <td data-label="Issue" className="cell-wrap">{sanitize(c.issue_title)}</td>
                      <td data-label="Difficulty">{humanize(c.difficulty)}</td>
                      <td data-label="Results">
                        <span className="result-list">
                          {(c.results as unknown as CaseResult[]).map((r) => (
                            <span key={r.eval} className="result-item"><span className="mono faint">{r.eval}</span> <VerdictBadge verdict={r.verdict} status="succeeded" /></span>
                          ))}
                          {!c.results.length ? <span className="faint">Not run yet</span> : null}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
    </div>
  );
}

export function CaseDetail() {
  const { id = "" } = useParams();
  const query = useCase(id);
  if (query.isPending) return <div className="page"><Skeleton lines={8} label="Loading the case" /></div>;
  if (query.isError) {
    return (
      <div className="page">
        <p className="crumb"><Link to="/cases">Cases</Link> / <span className="mono">{id}</span></p>
        <ErrorState error={query.error} onRetry={() => void query.refetch()} what="the case" />
      </div>
    );
  }
  const c = query.data;
  const results = c.results as unknown as CaseResult[];

  return (
    <div className="page">
      <p className="crumb"><Link to="/cases">Cases</Link> / <span className="mono">{c.id}</span></p>
      <div className="section-head">
        <h1 className="page-title">{sanitize(c.issue_title)}</h1>
        {DEMO ? null : <Link className="btn primary" to={`/runs/new?case=${encodeURIComponent(c.id)}`}>Run this case</Link>}
      </div>
      <dl className="readouts">
        <div><dt>Repository</dt><dd className="mono">{shortRepo(c.repo)}</dd></div>
        <div><dt>Difficulty</dt><dd>{humanize(c.difficulty)}</dd></div>
        {c.issue_url ? (
          <div><dt>Issue</dt><dd><a href={c.issue_url} target="_blank" rel="noreferrer" className="mono">
            {c.issue_url.replace("https://github.com/", "")}<ExternalLink className="icon icon-inline" aria-hidden="true" />
            <span className="visually-hidden"> (opens GitHub in a new tab)</span></a></dd></div>
        ) : null}
      </dl>
      {c.notes ? <p className="muted measure">{sanitize(c.notes)}</p> : null}
      <div className="case-grid">
        <section aria-labelledby="results-heading">
          <h2 id="results-heading">Eval results</h2>
          {results.length ? (
            <table className="data">
              <thead>
                <tr><th scope="col">Eval</th><th scope="col">Result</th><th scope="col">Category</th><th scope="col" className="num-col">Steps</th><th scope="col" className="num-col">Tokens</th><th scope="col">Run</th></tr>
              </thead>
              <tbody>
                {results.map((r) => (
                  <tr key={r.eval}>
                    <td data-label="Eval"><Link className="mono" to={`/evals/${encodeURIComponent(r.eval)}`}>{r.eval}</Link></td>
                    <td data-label="Result"><VerdictBadge verdict={r.verdict} status="succeeded" /></td>
                    <td data-label="Category">{humanize(r.category)}</td>
                    <td data-label="Steps" className="num-col mono">{r.steps ?? "–"}</td>
                    <td data-label="Tokens" className="num-col mono">{num(r.tokens)}</td>
                    <td data-label="Run"><span className="run-cell">{r.trace ? <RunMatrix trace={r.trace} budget={25} size="s" /> : null}<RunLink id={r.run_id} /></span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <p className="faint">No eval has run this case yet.</p>}
        </section>
        <section aria-labelledby="issue-heading">
          <h2 id="issue-heading">The issue, as the agent sees it</h2>
          <IssueBody source={c.issue_body} />
        </section>
      </div>
    </div>
  );
}

/** The issue text, shortened until the reader asks for all of it. */
function IssueBody({ source }: { source: string }) {
  const [open, setOpen] = useState(source.length < 1400);
  return (
    <div className={`issue-body${open ? " is-open" : ""}`}>
      <Markdown source={source} />
      {open ? null : (
        <button type="button" className="btn btn-small issue-more" onClick={() => setOpen(true)}>Show the whole issue</button>
      )}
    </div>
  );
}
