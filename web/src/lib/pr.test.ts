import { describe, expect, it } from "vitest";
import type { Run } from "../api/types";
import { prPanelState } from "./pr";

type R = Pick<Run, "source_type" | "status" | "verdict" | "pr_url">;
const issue = (o: Partial<R> = {}): R => ({ source_type: "issue_url", status: "succeeded", verdict: "verified", pr_url: null, ...o });
const live = { demo: false, hasToken: true };

describe("prPanelState", () => {
  it("is hidden for case and local runs", () => {
    expect(prPanelState(issue({ source_type: "case" }), live).kind).toBe("hidden");
    expect(prPanelState(issue({ source_type: "local" }), live).kind).toBe("hidden");
  });

  it("links an already opened pull request, even in the demo", () => {
    expect(prPanelState(issue({ pr_url: "https://github.com/o/r/pull/2" }), { demo: true, hasToken: false }))
      .toEqual({ kind: "opened", url: "https://github.com/o/r/pull/2" });
  });

  it("is read-only in the demo", () => {
    expect(prPanelState(issue(), { demo: true, hasToken: false }).kind).toBe("demo");
  });

  it("waits until the run finishes", () => {
    expect(prPanelState(issue({ status: "running", verdict: null }), live).kind).toBe("waiting");
    expect(prPanelState(issue({ status: "queued", verdict: null }), live).kind).toBe("waiting");
  });

  it("asks for the token before any request", () => {
    expect(prPanelState(issue(), { demo: false, hasToken: false }).kind).toBe("needs-token");
  });

  it("allows opening only verified fixes; others can still be previewed", () => {
    expect(prPanelState(issue(), live)).toEqual({ kind: "ready", canOpen: true, openBlockedReason: null });
    for (const verdict of ["rejected", "unverified", null]) {
      const s = prPanelState(issue({ verdict }), live);
      expect(s).toMatchObject({ kind: "ready", canOpen: false });
    }
    expect(prPanelState(issue({ status: "failed", verdict: null }), live)).toMatchObject({ kind: "ready", canOpen: false });
  });
});
