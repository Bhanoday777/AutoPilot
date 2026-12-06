import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SWEEP_MS } from "./grid";
import { useProofSequence } from "./useProofSequence";

function mockReducedMotion(reduce: boolean) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: reduce && query.includes("prefers-reduced-motion"),
    media: query,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

describe("useProofSequence", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    mockReducedMotion(false);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    Object.defineProperty(document, "hidden", { configurable: true, value: false });
  });

  it("runs red, then sweeping, then verified, and stops", () => {
    const { result } = renderHook(() => useProofSequence(true));
    expect(result.current.phase).toBe("red");
    expect(result.current.still).toBe(false);
    act(() => { vi.advanceTimersByTime(SWEEP_MS + 400); });
    expect(result.current.phase).toBe("verified");
  });

  it("shows the finished frame at once under reduced motion", () => {
    mockReducedMotion(true);
    const { result } = renderHook(() => useProofSequence(true));
    expect(result.current.still).toBe(true);
    expect(result.current.phase).toBe("verified");
  });

  it("is still when the background is off", () => {
    const { result } = renderHook(() => useProofSequence(false));
    expect(result.current.still).toBe(true);
    expect(result.current.phase).toBe("verified");
  });

  it("pauses while the tab is hidden and resumes when it is shown", () => {
    const { result } = renderHook(() => useProofSequence(true));
    expect(result.current.paused).toBe(false);
    act(() => {
      Object.defineProperty(document, "hidden", { configurable: true, value: true });
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(result.current.paused).toBe(true);
    act(() => {
      Object.defineProperty(document, "hidden", { configurable: true, value: false });
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(result.current.paused).toBe(false);
  });

  it("restarts from red when replayed", () => {
    const { result } = renderHook(() => useProofSequence(true));
    act(() => { vi.advanceTimersByTime(SWEEP_MS + 400); });
    expect(result.current.phase).toBe("verified");
    const before = result.current.playId;
    act(() => result.current.replay());
    expect(result.current.playId).toBe(before + 1);
    expect(result.current.phase).toBe("red");
    act(() => { vi.advanceTimersByTime(SWEEP_MS + 400); });
    expect(result.current.phase).toBe("verified");
  });
});
