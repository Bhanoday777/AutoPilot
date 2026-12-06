import { Link } from "react-router-dom";
import type { EvalCase } from "../api/types";
import { humanize } from "../lib/format";

/**
 * An eval's cases as a grid of tiles: filled green = resolved, outlined = not resolved. The words say it
 * too ("resolved" or the reason it wasn't), so colour is never the only signal.
 */
export function CaseTiles({ cases }: { cases: EvalCase[] }) {
  return (
    <ul className="case-tiles">
      {cases.map((c) => {
        const ok = c.category === "resolved" || c.verdict === "verified";
        return (
          <li key={c.case_id}>
            <Link to={`/cases/${encodeURIComponent(c.case_id)}`} className={`tile ${ok ? "is-resolved" : "is-open"}`}>
              <span className="tile-id mono">{c.case_id}</span>
              <span className="tile-state">{ok ? "Resolved" : humanize(c.category ?? "not resolved")}</span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
