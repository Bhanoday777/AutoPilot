import type { Run } from "../api/types";
import { isTerminal } from "../api/types";

/** What the pull request panel can offer for a run. Pure, so it is unit-tested on its own. */
export type PrPanelState =
  | { kind: "hidden" }
  | { kind: "opened"; url: string }
  | { kind: "demo"; message: string }
  | { kind: "waiting"; message: string }
  | { kind: "needs-token"; message: string }
  | { kind: "ready"; canOpen: boolean; openBlockedReason: string | null };

export function prPanelState(run: Pick<Run, "source_type" | "status" | "verdict" | "pr_url">,
  opts: { demo: boolean; hasToken: boolean }): PrPanelState {
  if (run.source_type !== "issue_url") return { kind: "hidden" };
  if (run.pr_url) return { kind: "opened", url: run.pr_url };
  if (opts.demo) {
    return { kind: "demo", message: "Pull requests are built and opened from the local app. The demo is read-only." };
  }
  if (!isTerminal(run.status)) return { kind: "waiting", message: "You can preview the pull request once the run finishes." };
  if (!opts.hasToken) return { kind: "needs-token", message: "Add your API token in Settings to preview or open a pull request." };
  if (run.verdict !== "verified") {
    return { kind: "ready", canOpen: false, openBlockedReason: "Only verified fixes can be opened as a pull request." };
  }
  return { kind: "ready", canOpen: true, openBlockedReason: null };
}
