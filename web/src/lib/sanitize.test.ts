import { describe, expect, it } from "vitest";
import { sanitize } from "./sanitize";

describe("sanitize", () => {
  it("masks API keys and tokens", () => {
    const text = "gsk_abcdefghijklmnop sk-or-v1-abcdefghijkl github_pat_11ABCDEFG_xyz ghp_abcdefghijkl AIzaSyA1234567890abcdefghijk";
    const out = sanitize(text);
    for (const secret of ["gsk_abc", "sk-or-v1", "github_pat_11", "ghp_abc", "AIzaSy"]) expect(out).not.toContain(secret);
  });

  it("replaces absolute home paths, keeping only the file name", () => {
    expect(sanitize("C:\\Users\\someone\\proj\\runs\\x.json missing")).toBe("<local>/x.json missing");
    expect(sanitize("C:\\\\Users\\\\someone\\\\proj\\\\a.py")).toBe("<local>/a.py");
    expect(sanitize("see /home/someone/work/a.py")).toBe("see <local>/a.py");
    expect(sanitize("/Users/someone/a.py")).toBe("<local>/a.py");
  });

  it("leaves repo-relative paths and normal text alone", () => {
    expect(sanitize("calc/stats.py (lines 1-19 of 19)")).toBe("calc/stats.py (lines 1-19 of 19)");
    expect(sanitize("org_***")).toBe("org_***");
    expect(sanitize(null)).toBe("");
  });
});
