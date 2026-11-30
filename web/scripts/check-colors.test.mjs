import { describe, expect, it } from "vitest";
import { findProblems, isBanned } from "./check-colors.mjs";

describe("check-colors", () => {
  it("bans blue, indigo, violet and purple", () => {
    expect(isBanned(0x25, 0x63, 0xeb)).toBe(true); // blue-600
    expect(isBanned(0x63, 0x66, 0xf1)).toBe(true); // indigo-500
    expect(isBanned(0x8b, 0x5c, 0xf6)).toBe(true); // violet-500
  });

  it("allows the accent, verdict colours and greys", () => {
    expect(isBanned(0xb0, 0x16, 0x6c)).toBe(false); // magenta accent, hue ~327
    expect(isBanned(0x2f, 0x7a, 0x3b)).toBe(false); // verified green
    expect(isBanned(0x1d, 0x1d, 0x1c)).toBe(false); // graphite
    expect(isBanned(0x5b, 0x5b, 0x60)).toBe(false); // near-grey with a blue cast
  });

  it("finds hex, rgb, hsl, named colours and utility classes", () => {
    const css = "a{color:#2563eb}\nb{color:rgb(99, 102, 241)}\nc{color:hsl(260 80% 50%)}\nd{color: rebeccapurple;}";
    expect(findProblems(css, ".css").map((p) => p.line)).toEqual([1, 2, 3, 4]);
    expect(findProblems('<div className="text-blue-500" />', ".tsx")).toHaveLength(1);
    expect(findProblems("a{color:#b0166c;background:#f3f3f1}", ".css")).toHaveLength(0);
  });
});
