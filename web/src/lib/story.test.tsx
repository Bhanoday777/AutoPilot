import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { RunMatrix, describeTrace } from "../components/RunMatrix";
import { makeStep } from "../test/fakes";
import { listLine, milestones, outcomeSentence, traceOf } from "./story";

const REPRO = "tests/test_autopilot_repro.py";
const fixRun = [
  makeStep(1, { tool: "search_code", args: { pattern: "median" }, result: "calc/stats.py:3" }),
  makeStep(2, { tool: "create_file", args: { path: REPRO, content: "def test_x():\n    assert median([1,2,3,4]) == 2.5" }, result: "Created" }),
  makeStep(3, { tool: "run_tests", args: { target: REPRO }, result: "exit_code=1\n    assert median([1, 2, 3, 4]) == 2.5\nE   assert 3 == 2.5\n1 failed" }),
  makeStep(4, { tool: "edit_file", args: { path: "calc/stats.py" }, result: "ERROR: old_str not found" }),
  makeStep(5, { tool: "edit_file", args: { path: "calc/stats.py" }, result: "Edited calc/stats.py" }),
  makeStep(6, { tool: "run_tests", args: { target: REPRO }, result: "exit_code=0\n1 passed" }),
  makeStep(7, { tool: "run_tests", args: { target: "" }, result: "exit_code=0\n4 passed" }),
  makeStep(8, { tool: null, args: {}, result: "(accepted as finish: full suite passed)" }),
];

describe("run story", () => {
  it("draws one character per step, the same alphabet as the API", () => {
    expect(traceOf(fixRun)).toBe("ewfrwppd");
    expect(traceOf([{ ...fixRun[0]!, attempt: 1 }, { ...fixRun[1]!, attempt: 2 }])).toBe("e|w");
  });

  it("finds the milestones that make a fix believable", () => {
    const m = milestones(fixRun);
    expect(m).toMatchObject({ wroteTest: 2, reproduced: 3, changed: 5, changedPath: "calc/stats.py", testPasses: 6, suitePasses: 7, finished: 8, refused: 1 });
    expect(m.failure).toBe("    assert median([1, 2, 3, 4]) == 2.5\nE   assert 3 == 2.5");
    expect(m.testCode).toContain("def test_x");
  });

  it("says what happened in one sentence", () => {
    const base = { steps: 8, max_steps: 25, elapsed_seconds: 182, error: null, source_type: "issue_url" as const, pr_url: null };
    const ver = { verdict: "verified" as const, summary: "", checks: [{ name: "Full test suite", status: "pass" as const, reason: "" }, { name: "Diff size", status: "pass" as const, reason: "" }, { name: "Hidden", status: "skip" as const, reason: "" }] };
    expect(outcomeSentence({ ...base, status: "succeeded", verdict: "verified" }, milestones(fixRun), ver))
      .toBe("Autopilot reproduced the bug with a new test at step 3, changed calc/stats.py, and the verifier passed all 2 checks. Ready to open as a pull request.");
    expect(outcomeSentence({ ...base, status: "succeeded", verdict: "rejected" }, milestones(fixRun.slice(0, 3)), null))
      .toBe("No verified fix after 8 of 25 steps: it reproduced the bug but never changed the source.");
    expect(outcomeSentence({ ...base, status: "running", verdict: null }, milestones(fixRun.slice(0, 2)), null))
      .toContain("Wrote a test at step 2");
  });

  it("summarises runs for lists", () => {
    expect(listLine({ status: "succeeded", verdict: "verified", steps: 12, elapsed_seconds: 182, attempt: 1, attempts: 1 })).toBe("Fixed in 12 steps, 3:02");
    expect(listLine({ status: "running", verdict: null, steps: 4, elapsed_seconds: 60, attempt: 2, attempts: 3 })).toBe("Working, step 4, attempt 2 of 3");
  });
});

describe("RunMatrix", () => {
  it("describes the run for screen readers and draws the unused budget", () => {
    const { container } = render(<RunMatrix trace="ewfrwppd" budget={25} />);
    expect(screen.getByRole("img")).toHaveAccessibleName(
      "8 of 25 steps: 1 read or searched, 2 edited, 1 refused by a guardrail, 1 failing test runs, 2 passing test runs, then finished.");
    expect(container.querySelectorAll(".rb-empty")).toHaveLength(17);
    expect(container.querySelectorAll(".rb-refused")).toHaveLength(1);
  });

  it("separates attempts", () => {
    expect(describeTrace("eef|ewppd", 25)).toMatch(/over 2 attempts/);
  });
});
