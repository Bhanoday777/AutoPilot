import { Link, useSearchParams } from "react-router-dom";
import { useRuns } from "../api/queries";
import { RunsTable } from "../components/RunsTable";
import { MatrixLegend } from "../components/RunMatrix";
import { Empty, ErrorState, Skeleton } from "../components/States";
import { DEMO } from "../config";

const PAGE = 20;
const STATUSES = ["queued", "running", "succeeded", "failed", "cancelled"];
const STATUS_TEXT: Record<string, string> = { queued: "Queued", running: "Running", succeeded: "Finished", failed: "Failed", cancelled: "Cancelled" };
const VERDICTS = ["verified", "unverified", "rejected"];

export function RunsList() {
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "";
  const verdict = params.get("verdict") ?? "";
  const offset = Math.max(0, Number(params.get("offset")) || 0);
  const runs = useRuns({ status, verdict, limit: PAGE, offset });

  const update = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "offset") next.delete("offset");
    setParams(next);
  };

  const total = runs.data?.total ?? 0;
  const filtered = !!(status || verdict);

  return (
    <div className="page">
      <div className="section-head">
        <h1 className="page-title">Runs</h1>
        {DEMO ? null : <Link className="btn" to="/runs/new">New run</Link>}
      </div>
      <form className="filters" onSubmit={(e) => e.preventDefault()} aria-label="Filter runs">
        <label>
          Status
          <select value={status} onChange={(e) => update("status", e.target.value)}>
            <option value="">Any</option>
            {STATUSES.map((s) => <option key={s} value={s}>{STATUS_TEXT[s]}</option>)}
          </select>
        </label>
        <label>
          Verdict
          <select value={verdict} onChange={(e) => update("verdict", e.target.value)}>
            <option value="">Any</option>
            {VERDICTS.map((v) => <option key={v} value={v}>{v.charAt(0).toUpperCase() + v.slice(1)}</option>)}
          </select>
        </label>
        {filtered ? <button type="button" className="btn btn-small" onClick={() => setParams(new URLSearchParams())}>Clear filters</button> : null}
        <p className="filters-count" aria-live="polite">{runs.data ? `${total} run${total === 1 ? "" : "s"}` : ""}</p>
      </form>

      {runs.isPending ? <Skeleton lines={10} label="Loading runs" />
        : runs.isError ? <ErrorState error={runs.error} onRetry={() => void runs.refetch()} what="runs" />
          : runs.data.items.length ? (
            <>
              <MatrixLegend />
              <RunsTable runs={runs.data.items} />
              {total > PAGE ? (
                <nav className="pager" aria-label="Pages">
                  <button type="button" className="btn btn-small" disabled={offset === 0}
                    onClick={() => update("offset", String(Math.max(0, offset - PAGE)))}>Newer</button>
                  <span className="mono">{offset + 1}–{Math.min(offset + PAGE, total)} of {total}</span>
                  <button type="button" className="btn btn-small" disabled={offset + PAGE >= total}
                    onClick={() => update("offset", String(offset + PAGE))}>Older</button>
                </nav>
              ) : null}
            </>
          ) : filtered ? (
            <Empty title="No runs match these filters">
              <button type="button" className="btn btn-small" onClick={() => setParams(new URLSearchParams())}>Clear filters</button>
            </Empty>
          ) : (
            <Empty title="No runs yet">{DEMO ? null : <p><Link to="/runs/new">Start a run</Link> to see it here.</p>}</Empty>
          )}
    </div>
  );
}
