import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { parseDiff } from "../lib/diff";
import { DiffView } from "./DiffView";

vi.mock("../lib/highlight", () => ({ useHighlightedLines: () => null }));

const DIFF = `diff --git a/calc/stats.py b/calc/stats.py
index 1111111..2222222 100644
--- a/calc/stats.py
+++ b/calc/stats.py
@@ -16,4 +16,6 @@ def median(values: list[float]) -> float:
     ordered = sorted(values)
-    return ordered[mid]
+    if len(ordered) % 2 == 0:
+        return (ordered[mid - 1] + ordered[mid]) / 2
+    return ordered[mid]
     # end
diff --git a/tests/test_repro.py b/tests/test_repro.py
new file mode 100644
index 0000000..3333333
--- /dev/null
+++ b/tests/test_repro.py
@@ -0,0 +1,2 @@
+def test_x():
+    assert True
\\ No newline at end of file
`;

describe("parseDiff", () => {
  it("parses files, change kinds and line numbers", () => {
    const [stats, repro] = parseDiff(DIFF);
    expect(stats).toMatchObject({ path: "calc/stats.py", change: "modified", additions: 3, deletions: 1 });
    expect(stats!.hunks[0]!.section).toBe("def median(values: list[float]) -> float:");
    expect(stats!.hunks[0]!.lines.map((l) => [l.kind, l.oldNo, l.newNo])).toEqual([
      ["ctx", 16, 16], ["del", 17, null], ["add", null, 17], ["add", null, 18], ["add", null, 19], ["ctx", 18, 20],
    ]);
    expect(repro).toMatchObject({ path: "tests/test_repro.py", change: "added", additions: 2, deletions: 0 });
    expect(repro!.hunks[0]!.lines.at(-1)).toMatchObject({ kind: "note", text: "No newline at end of file" });
  });

  it("returns nothing for an empty diff and handles CRLF", () => {
    expect(parseDiff("")).toEqual([]);
    expect(parseDiff(DIFF.replace(/\n/g, "\r\n"))[0]!.additions).toBe(3);
  });
});

describe("DiffView", () => {
  it("renders each file with its counts and marks added and removed lines for screen readers", () => {
    render(<DiffView diff={DIFF} />);
    const stats = screen.getByRole("region", { name: "calc/stats.py, 3 added, 1 removed" });
    expect(within(stats).getByText("Modified")).toBeInTheDocument();
    expect(within(stats).getAllByText("Added:")).toHaveLength(3);
    expect(within(stats).getAllByText("Removed:")).toHaveLength(1);
    expect(screen.getByRole("region", { name: /tests\/test_repro\.py/ })).toHaveTextContent("New file");
  });

  it("says when there are no changes", () => {
    render(<DiffView diff="" />);
    expect(screen.getByText("No changes.")).toBeInTheDocument();
  });

  it("never shows an absolute local path that slipped into a diff line", () => {
    const leaky = DIFF.replace("    assert True", "    path = 'C:\\\\Users\\\\someone\\\\repo\\\\x.py'");
    render(<DiffView diff={leaky} />);
    expect(document.body.textContent).not.toContain("someone");
  });
});
