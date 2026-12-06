import { Check, CircleSlash, Clock, LoaderCircle, Minus, X, type LucideIcon } from "lucide-react";
import type { RunStatus } from "../api/types";

export type Tone = "ok" | "bad" | "warn" | "neutral";

export interface Look {
  tone: Tone;
  Icon: LucideIcon;
  label: string;
}

/**
 * Verdict first (verified / rejected / unverified); without one, the run status. Colour is never the
 * only signal: every look pairs a tone with an icon and a word.
 */
export function verdictLook(verdict: string | null | undefined, status?: RunStatus | null): Look {
  if (verdict === "verified") return { tone: "ok", Icon: Check, label: "Verified" };
  if (verdict === "rejected") return { tone: "bad", Icon: X, label: "Rejected" };
  if (verdict === "unverified") return { tone: "warn", Icon: Minus, label: "Unverified" };
  switch (status) {
    case "queued":
      return { tone: "warn", Icon: Clock, label: "Queued" };
    case "running":
      return { tone: "warn", Icon: LoaderCircle, label: "Running" };
    case "failed":
      return { tone: "bad", Icon: X, label: "Failed" };
    case "cancelled":
      return { tone: "neutral", Icon: CircleSlash, label: "Cancelled" };
    default:
      return { tone: "warn", Icon: Minus, label: "Not verified" };
  }
}

export function VerdictBadge({ verdict, status, detail, large = false }: {
  verdict: string | null | undefined;
  status?: RunStatus | null;
  detail?: string;
  large?: boolean;
}) {
  const { tone, Icon, label } = verdictLook(verdict, status);
  const spinning = !verdict && status === "running";
  return (
    <span className={`badge tone-${tone}${large ? " badge-large" : ""}`} data-tone={tone}>
      <Icon className={spinning ? "icon spin" : "icon"} aria-hidden="true" strokeWidth={2.25} />
      <span className="badge-text">
        <span className="badge-label">{label}</span>
        {detail ? <span className="badge-detail">, {detail}</span> : null}
      </span>
    </span>
  );
}

/** Test outcome marks used in check lists and the timeline. */
export const CHECK_LOOK: Record<string, { tone: Tone; Icon: LucideIcon; label: string }> = {
  pass: { tone: "ok", Icon: Check, label: "Passed" },
  fail: { tone: "bad", Icon: X, label: "Failed" },
  warn: { tone: "warn", Icon: Minus, label: "Warning" },
  skip: { tone: "neutral", Icon: Minus, label: "Skipped" },
};
