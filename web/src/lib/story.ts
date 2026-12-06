import type { Run, Step, Verification } from "../api/types";
import { duration } from "./format";
import { sanitize } from "./sanitize";
import { outcome } from "./steps";

/**
 * A run's story: what kind of step each one was (the ribbon) and the milestones that make a fix
 * believable (a failing test, the change, the passing test, the green suite).
 */

/** Same alphabet as the API's `trace` (autopilot/server/trace.py). */
export type StepKind = "e" | "w" | "r" | "f" | "p" | "d" | "n";

export function stepKind(step: Pick<Step, "tool" | "result">): StepKind {
  const r = step.result ?? "";
  if (!step.tool) return r.startsWith("(accepted as finish") ? "d" : "n";
  if (r.startsWith("ERROR")) return "r";
  if (step.tool === "finish") return "d";
  if (step.tool === "run_tests") return r.startsWith("exit_code=0") ? "p" : "f";
  if (step.tool === "run_command" && r.startsWith("exit_code=") && !r.startsWith("exit_code=0")) return "f";
  return step.tool === "edit_file" || step.tool === "create_file" ? "w" : "e";
}

/** The trace for a list of steps, with "|" where a new attempt starts. */
export function traceOf(steps: Pick<Step, "tool" | "result" | "attempt">[]): string {
  let out = "";
  steps.forEach((s, i) => {
    if (i > 0 && (s.attempt ?? 1) !== (steps[i - 1]!.attempt ?? 1)) out += "|";
    out += stepKind(s);
  });
  return out;
}

const REPRO = "test_autopilot_repro";

export interface Milestones {
  /** 1-based step positions. */
  wroteTest?: number;
  reproduced?: number;
  changed?: number;
  changedPath?: string;
  testPasses?: number;
  suitePasses?: number;
  finished?: number;
  refused: number;
  /** The new test as last written, and the failure it produced on the old code. */
  testCode?: string;
  failure?: string;
  /** The result line of the full-suite run that passed, e.g. "4 passed in 0.02s". */
  suiteResult?: string;
}

const str = (v: unknown): string => (typeof v === "string" ? v : "");

/** Reads the milestones from the steps of one attempt (the kept one, or the latest while live). */
export function milestones(steps: Step[]): Milestones {
  const m: Milestones = { refused: 0 };
  steps.forEach((s, i) => {
    const n = i + 1;
    const k = stepKind(s);
    const a = s.args as Record<string, unknown>;
    const path = str(a.path);
    const target = str(a.target);
    if (k === "r") m.refused += 1;
    if (k === "w" && path.includes(REPRO)) {
      m.wroteTest ??= n;
      if (s.tool === "create_file") m.testCode = str(a.content);
    }
    if (m.wroteTest && !m.reproduced && s.tool === "run_tests" && target.includes(REPRO) && k === "f") {
      m.reproduced = n;
      m.failure = failureLines(s.result);
    }
    if (m.reproduced && !m.changed && k === "w" && !path.startsWith("test")) {
      m.changed = n;
      m.changedPath = path;
    }
    if (m.changed && !m.testPasses && s.tool === "run_tests" && target.includes(REPRO) && k === "p") m.testPasses = n;
    if (m.changed && !m.suitePasses && s.tool === "run_tests" && !target && k === "p") {
      m.suitePasses = n;
      m.suiteResult = outcome(s).text;
    }
    if (k === "d") m.finished = n;
  });
  return m;
}

/** The assertion lines of a pytest failure, else its last lines. */
export function failureLines(result: string): string {
  const lines = sanitize(result).split("\n");
  const asserts = lines.filter((l) => /^\s*(assert\b|E\s)/.test(l));
  return (asserts.length ? asserts.slice(0, 6) : lines.filter((l) => l.trim()).slice(-6)).join("\n");
}

/** The steps that belong to the attempt the run kept (or the latest attempt while it runs). */
export function keptAttemptSteps<T extends { attempt?: number }>(steps: T[], kept: number | null): T[] {
  if (!steps.length) return steps;
  const want = kept ?? steps.at(-1)!.attempt ?? 1;
  return steps.filter((s) => (s.attempt ?? 1) === want);
}

/** One sentence that says what happened, for the run page and run lists. */
export function outcomeSentence(run: Pick<Run, "status" | "verdict" | "steps" | "max_steps" | "elapsed_seconds" | "error" | "source_type" | "pr_url">,
  m: Milestones | null, verification: Verification | null): string {
  const passed = verification?.checks.filter((c) => c.status === "pass").length;
  const scored = verification?.checks.filter((c) => c.status !== "skip").length;
  if (run.status === "queued") return "Waiting in the queue.";
  if (run.status === "running") {
    if (!m || !m.wroteTest) return "Reading the code to understand the issue.";
    if (!m.reproduced) return `Wrote a test at step ${m.wroteTest}; checking that it fails on the current code.`;
    if (!m.changed) return `Reproduced the bug at step ${m.reproduced}; working on the fix.`;
    return `Changed ${m.changedPath ?? "the code"} at step ${m.changed}; running the tests.`;
  }
  if (run.status === "cancelled") return `Cancelled after ${run.steps} steps. Nothing was changed outside the sandbox.`;
  if (run.verdict === "verified") {
    const parts = [m?.reproduced ? `reproduced the bug with a new test at step ${m.reproduced}` : "fixed the bug",
      m?.changedPath ? `changed ${m.changedPath}` : null,
      scored ? `and the verifier passed ${passed === scored ? `all ${scored}` : `${passed} of ${scored}`} check${scored === 1 ? "" : "s"}` : "and the verifier passed it"]
      .filter(Boolean);
    const next = run.pr_url ? " The pull request is open." : run.source_type === "issue_url" ? " Ready to open as a pull request." : "";
    return `Autopilot ${parts.join(", ")}.${next}`;
  }
  if (run.status === "failed" && !run.verdict) return `The run stopped before a fix could be checked: ${sanitize(run.error) || "an error"}.`;
  const why = !m?.reproduced ? "it never reproduced the bug in a failing test"
    : !m.changed ? "it reproduced the bug but never changed the source"
      : "its change did not pass the verifier";
  const fails = verification?.checks.filter((c) => c.status === "fail").map((c) => c.name.toLowerCase()) ?? [];
  return `No verified fix after ${run.steps} of ${run.max_steps} steps: ${why}${fails.length ? ` (failed: ${fails.slice(0, 3).join(", ")})` : ""}.`;
}

/** The short line under a run's title in lists. */
export function listLine(run: Pick<Run, "status" | "verdict" | "steps" | "elapsed_seconds" | "attempt" | "attempts">): string {
  const time = duration(run.elapsed_seconds);
  const tries = (run.attempts ?? 1) > 1 ? `, attempt ${run.attempt} of ${run.attempts}` : "";
  if (run.status === "queued") return "Waiting in the queue";
  if (run.status === "running") return `Working, step ${run.steps}${tries}`;
  if (run.status === "cancelled") return `Cancelled after ${run.steps} steps`;
  if (run.verdict === "verified") return `Fixed in ${run.steps} steps, ${time}${tries}`;
  if (run.status === "failed" && !run.verdict) return `Stopped with an error after ${run.steps} steps`;
  return `No verified fix after ${run.steps} steps, ${time}${tries}`;
}

/** "assert 3 == 2.5" in a pytest failure, said plainly: "returned 3, expected 2.5". Falls back to the first line. */
export function failureSummary(failure: string | undefined): string {
  if (!failure) return "";
  const m = failure.match(/^E\s+assert (.+?) == (.+)$/m);
  if (m) return `returned ${m[1]!.trim()}, expected ${m[2]!.trim()}`;
  const first = failure.split("\n").map((l) => l.replace(/^E\s+/, "").trim()).find(Boolean) ?? "";
  return first.length > 64 ? `${first.slice(0, 61)}...` : first;
}

/** "4 passed in 0.02s" becomes "full suite 4 passed". */
export function suiteSummary(result: string | undefined): string {
  const m = result?.match(/(\d+) passed/);
  return m ? `full suite ${m[1]} passed` : "full suite passed";
}
