import type { Step } from "../api/types";
import { sanitize } from "./sanitize";

export type OutcomeKind = "pass" | "fail" | "error" | "info" | "finish" | "none";

export interface Outcome {
  kind: OutcomeKind;
  text: string;
}

const str = (v: unknown): string => (typeof v === "string" ? v : v === undefined || v === null ? "" : String(v));

/** The tool name as shown; a step without a tool call is the agent's final message. */
export function toolLabel(step: Step): string {
  return step.tool ?? (step.result.startsWith("(accepted as finish") ? "finish" : "message");
}

/** One short line describing the call's arguments. */
export function argSummary(step: Step): string {
  const a = step.args as Record<string, unknown>;
  switch (step.tool) {
    case "read_file": {
      const start = a.line_start ?? a.start_line;
      const end = a.line_end ?? a.end_line;
      return `${str(a.path)}${start !== undefined ? `  ${str(start)}–${str(end)}` : ""}`;
    }
    case "search_code":
      return `"${str(a.pattern)}"${a.file_glob ? `  in ${str(a.file_glob)}` : ""}${a.path ? `  under ${str(a.path)}` : ""}`;
    case "run_tests":
      return str(a.target) || "full suite";
    case "edit_file":
    case "create_file":
      return str(a.path);
    case "list_files":
      return str(a.path) || ".";
    case "run_command":
      return str(a.command);
    case "git_diff":
      return "";
    case "finish":
      return a.gave_up === true ? "gave up" : "";
    default:
      return "";
  }
}

const firstLine = (s: string): string => (s.split("\n").find((l) => l.trim() !== "") ?? "").trim();

/** What happened, in one line: test counts for test runs, the error for refused calls. */
export function outcome(step: Step): Outcome {
  const r = sanitize(step.result);
  if (!step.tool) {
    if (r.startsWith("(accepted as finish")) return { kind: "finish", text: "Accepted as finished: the full suite passed" };
    return { kind: "none", text: "No tool call" };
  }
  if (step.tool === "finish") {
    return r.startsWith("ERROR") ? { kind: "error", text: firstLine(r.slice(6)) } : { kind: "finish", text: firstLine(r) };
  }
  if (r.startsWith("ERROR")) return { kind: "error", text: firstLine(r.replace(/^ERROR:?\s*/, "")) };
  const exit = r.match(/^exit_code=(\d+)/);
  if (exit) {
    const summary = r.match(/(?:^|\n)=*\s*((?:\d+ (?:failed|passed|errors?|skipped|xfailed|xpassed|warnings?|subtests passed)[, ]*)+(?:in [\d.]+s)?)/);
    const text = summary?.[1]?.replace(/[ ,]+$/, "") ?? (exit[1] === "0" ? "passed" : `exit code ${exit[1]}`);
    if (step.tool === "run_tests") return { kind: exit[1] === "0" ? "pass" : "fail", text };
    return { kind: exit[1] === "0" ? "info" : "fail", text: exit[1] === "0" ? firstLine(r.slice(exit[0].length)) || "exit code 0" : text };
  }
  return { kind: "info", text: firstLine(r) };
}

/** The agent's own words for this step, if it wrote any (usually empty for this model). */
export function stepText(step: Step): string {
  if (step.tool === "finish") return sanitize(str((step.args as Record<string, unknown>).summary));
  return sanitize(step.text);
}

export interface StepSentence {
  /** What the agent did, in plain words. */
  text: string;
  /** A short verdict for the row: Passes, Fails, Refused, Done, or nothing for a plain read. */
  chip: "Passes" | "Fails" | "Refused" | "Done" | "";
  tone: "pass" | "fail" | "neutral";
  /** One more line when it matters: why a call was refused, or what a failing test said. */
  detail: string;
}

const REPRO_TEST = "test_autopilot_repro";

/** A step in plain language ("Ran the new test"); the raw tool call is shown only when the step is expanded. */
export function describeStep(step: Step): StepSentence {
  const a = step.args as Record<string, unknown>;
  const path = str(a.path);
  const target = str(a.target);
  const o = outcome(step);
  let text: string;
  switch (step.tool) {
    case "search_code":
      text = `Searched the code for “${str(a.pattern)}”`;
      break;
    case "read_file": {
      const start = a.start_line ?? a.line_start;
      const end = a.end_line ?? a.line_end;
      text = `Read ${path}${start !== undefined ? ` (lines ${str(start)}–${str(end)})` : ""}`;
      break;
    }
    case "list_files":
      text = "Looked at the project files";
      break;
    case "create_file":
      text = path.includes(REPRO_TEST) ? "Wrote the new test" : `Created ${path}`;
      break;
    case "edit_file":
      text = path.includes(REPRO_TEST) ? "Edited the new test" : `Edited ${path}`;
      break;
    case "run_tests":
      text = target.includes(REPRO_TEST) ? "Ran the new test" : target ? `Ran the tests in ${target}` : "Ran the full test suite";
      break;
    case "run_command":
      text = `Ran “${str(a.command)}”`;
      break;
    case "git_diff":
      text = "Looked at the changes so far";
      break;
    case "finish":
      text = "Finished and wrote the summary";
      break;
    default:
      text = o.kind === "finish" ? "Finished: the full suite passed" : "Replied without using a tool";
  }
  text = sanitize(text);
  switch (o.kind) {
    case "pass":
      return { text, chip: "Passes", tone: "pass", detail: "" };
    case "fail":
      return { text, chip: "Fails", tone: "fail", detail: o.text };
    case "error":
      return { text, chip: "Refused", tone: "fail", detail: o.text };
    case "finish":
      return { text, chip: "Done", tone: "pass", detail: "" };
    default:
      return { text, chip: "", tone: "neutral", detail: "" };
  }
}
