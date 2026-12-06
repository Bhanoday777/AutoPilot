import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { VerdictBadge, verdictLook } from "./VerdictBadge";

describe("VerdictBadge", () => {
  it.each([
    ["verified", null, "ok", "Verified"],
    ["rejected", null, "bad", "Rejected"],
    ["unverified", null, "warn", "Unverified"],
    [null, "running", "warn", "Running"],
    [null, "queued", "warn", "Queued"],
    [null, "failed", "bad", "Failed"],
    [null, "cancelled", "neutral", "Cancelled"],
  ] as const)("%s / %s is %s with the word %s", (verdict, status, tone, label) => {
    const { container } = render(<VerdictBadge verdict={verdict} status={status} />);
    expect(screen.getByText(label)).toBeInTheDocument();
    const badge = container.querySelector(".badge")!;
    expect(badge).toHaveAttribute("data-tone", tone);
    expect(badge.querySelector("svg")).toHaveAttribute("aria-hidden", "true"); // the word carries the meaning
  });

  it("a verdict wins over the status (a failed status can still carry a verdict)", () => {
    expect(verdictLook("verified", "failed").label).toBe("Verified");
  });

  it("verdict tones never reuse the accent", () => {
    for (const v of ["verified", "rejected", "unverified"]) expect(verdictLook(v).tone).not.toBe("accent");
  });

  it("shows the detail line in the large variant", () => {
    render(<VerdictBadge large verdict="verified" detail="9 of 9 checks passed" />);
    expect(screen.getByText(", 9 of 9 checks passed")).toBeInTheDocument();
  });
});
