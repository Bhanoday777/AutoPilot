import type { Check } from "../api/types";
import { sanitize } from "../lib/sanitize";
import { CHECK_LOOK } from "./VerdictBadge";

/** The verifier's checks, one row each: mark, name, reason. */
export function Checks({ checks }: { checks: Check[] }) {
  return (
    <ul className="checks">
      {checks.map((c) => {
        const look = CHECK_LOOK[c.status] ?? CHECK_LOOK.skip!;
        return (
          <li key={c.name} className={`check tone-${look.tone}`}>
            <look.Icon className="icon" aria-hidden="true" strokeWidth={2.25} />
            <span className="check-name"><span className="visually-hidden">{look.label}: </span>{c.name}</span>
            <span className="check-reason mono">{sanitize(c.reason)}</span>
          </li>
        );
      })}
    </ul>
  );
}
