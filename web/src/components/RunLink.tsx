import { Link } from "react-router-dom";
import { useDemoRuns } from "../api/queries";
import { DEMO } from "../config";

/** A run id that links to the run page, except in the demo when that run wasn't exported. */
export function RunLink({ id, step, children }: { id: string | null | undefined; step?: number; children?: React.ReactNode }) {
  const manifest = useDemoRuns();
  if (!id) return <span className="faint">–</span>;
  const content = children ?? <span className="mono">{id}</span>;
  if (DEMO && !manifest.data?.has(id)) {
    return <span title="This run isn't part of the demo">{content}</span>;
  }
  return <Link to={`/runs/${encodeURIComponent(id)}${step ? `?step=${step}` : ""}`}>{content}</Link>;
}
