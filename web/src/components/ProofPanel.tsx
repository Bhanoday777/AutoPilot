import { Check, Minus, X } from "lucide-react";
import type { Check as VerifierCheck } from "../api/types";
import { reached, type SequencePhase } from "../lib/grid";

/**
 * The proof, in two parts: what the new test did before the fix (red tint) and after it (solid green),
 * then the verifier's verdict. Used on the run page, and on the overview where `phase` reveals the
 * "after" and "verified" rows in step with the test grid's sweep.
 */
export interface ProofData {
  /** e.g. "returned 3, expected 2.5"; empty when the run never reproduced the bug. */
  beforeDetail: string;
  /** e.g. "full suite 4 passed"; empty when the fix never passed. */
  afterDetail: string;
  verdict: string | null;
  passedChecks: number;
  scoredChecks: number;
}

export function ProofPanel({ proof, phase = "verified", compact = false, finished = true }: {
  proof: ProofData;
  phase?: SequencePhase;
  compact?: boolean;
  /** False while a run is still going: missing rows say they are waiting instead of saying they failed. */
  finished?: boolean;
}) {
  const showAfter = reached(phase, "after");
  const showVerdict = reached(phase, "verified");
  const reproduced = proof.beforeDetail !== "";
  const fixed = proof.afterDetail !== "";
  return (
    <div className={`proof${compact ? " is-compact" : ""}`}>
      <div className={`proof-part proof-before${reproduced ? "" : " is-missing"}`}>
        <p className="proof-label">Before the fix</p>
        <p className="proof-result">
          {reproduced ? (<><X className="icon" aria-hidden="true" strokeWidth={2.5} /><strong>Fails</strong> <span>({proof.beforeDetail})</span></>)
            : <span>{finished ? "The new test never failed" : "Waiting for the new test to fail"}</span>}
        </p>
      </div>
      <div className={`proof-part proof-after${fixed ? "" : " is-missing"}${showAfter ? " is-shown" : ""}`} aria-hidden={!showAfter}>
        <p className="proof-label">After the fix</p>
        <p className="proof-result">
          {fixed ? (<><Check className="icon" aria-hidden="true" strokeWidth={2.5} /><strong>Passes</strong> <span>({proof.afterDetail})</span></>)
            : <span>{finished ? "The fix did not pass" : "Waiting for the fix"}</span>}
        </p>
      </div>
      <div className={`proof-verdict${showVerdict ? " is-shown" : ""}`} aria-hidden={!showVerdict} data-verdict={finished ? (proof.verdict ?? "none") : "pending"}>
        {!finished ? <Minus className="icon" aria-hidden="true" strokeWidth={2.5} />
          : proof.verdict === "verified" ? <Check className="icon" aria-hidden="true" strokeWidth={2.5} /> : <X className="icon" aria-hidden="true" strokeWidth={2.5} />}
        <span><strong>{!finished ? "Not verified yet" : proof.verdict === "verified" ? "Verified" : proof.verdict === "rejected" ? "Rejected" : "Not verified"}</strong>
          {finished && proof.scoredChecks ? `, ${proof.passedChecks} of ${proof.scoredChecks} checks` : null}</span>
      </div>
    </div>
  );
}

/** The verifier's checklist: filled squares for passed checks, an outlined square for ones that do not apply. */
export function VerifierChecklist({ checks }: { checks: VerifierCheck[] }) {
  return (
    <ul className="verifier">
      {checks.map((c) => (
        <li key={c.name} className={`vcheck is-${c.status}`}>
          <span className="vbox" aria-hidden="true">{c.status === "pass" ? <Check className="icon" strokeWidth={3} /> : c.status === "fail" ? <X className="icon" strokeWidth={3} /> : null}</span>
          <span className="vtext">
            <span className="vname"><span className="visually-hidden">{c.status === "pass" ? "Passed: " : c.status === "fail" ? "Failed: " : c.status === "warn" ? "Warning: " : "Not applicable: "}</span>{c.name}</span>
            <span className="vreason">{c.reason}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}
