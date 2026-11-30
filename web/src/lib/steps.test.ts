import { describe, expect, it } from "vitest";
import { makeStep } from "../test/fakes";
import { argSummary, outcome, toolLabel } from "./steps";

describe("step summaries", () => {
  it("summarises test runs by their counts", () => {
    const fail = makeStep(7, { tool: "run_tests", args: { target: "tests/t.py" },
      result: "exit_code=1\n== FAILURES ==\n...\n== short test summary ==\n1 failed in 0.02s" });
    expect(outcome(fail)).toEqual({ kind: "fail", text: "1 failed in 0.02s" });
    expect(argSummary(fail)).toBe("tests/t.py");
    const pass = makeStep(8, { tool: "run_tests", args: {}, result: "exit_code=0\n4 passed in 0.02s" });
    expect(outcome(pass)).toEqual({ kind: "pass", text: "4 passed in 0.02s" });
    expect(argSummary(pass)).toBe("full suite");
  });

  it("shows refused calls as errors", () => {
    const s = makeStep(5, { tool: "run_command", args: { command: "rm x" }, result: "ERROR: Command 'rm' is not allowed." });
    expect(outcome(s)).toEqual({ kind: "error", text: "Command 'rm' is not allowed." });
  });

  it("labels a step without a tool call", () => {
    const finish = makeStep(12, { tool: null, args: {}, result: "(accepted as finish: full suite passed, no changes since)" });
    expect(toolLabel(finish)).toBe("finish");
    expect(outcome(finish).kind).toBe("finish");
    expect(toolLabel(makeStep(3, { tool: null, args: {}, result: "(no tool call)" }))).toBe("message");
  });

  it("summarises searches and reads", () => {
    expect(argSummary(makeStep(1, { tool: "search_code", args: { pattern: "median", file_glob: "*.py" } }))).toBe('"median"  in *.py');
    expect(argSummary(makeStep(2))).toBe("calc/file2.py  1–200");
  });
});
