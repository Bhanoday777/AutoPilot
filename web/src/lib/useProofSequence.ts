import { useCallback, useEffect, useState } from "react";
import { PHASE_AT, SWEEP_MS, type SequencePhase } from "./grid";

/** True when the user asks the system for less motion. */
export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(prefersReducedMotion);
  useEffect(() => {
    const query = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    if (!query) return;
    const onChange = () => setReduced(query.matches);
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);
  return reduced;
}

export interface ProofSequence {
  /** Where the sequence is; the proof panel reveals its rows from this. */
  phase: SequencePhase;
  /** Changes every replay; used as the grid's key so the CSS animation restarts cleanly. */
  playId: number;
  /** True while the tab is hidden: the grid pauses and so does the clock. */
  paused: boolean;
  /** True when nothing moves: reduced motion, the background switched off, or the sequence has finished. */
  still: boolean;
  replay: () => void;
}

/**
 * The one sequence behind the hero: red, sweep to green, verified. A small clock advances only while the
 * tab is visible (requestAnimationFrame stops in hidden tabs; the clamp stops a long gap from skipping
 * ahead) and sets the phase at three moments, so the proof panel stays in step with the grid. The cells
 * themselves are animated by CSS; this hook costs a few state changes per play.
 *
 * `enabled` false (the background is off, or there is no real run to show) or reduced motion gives the
 * finished frame straight away.
 */
export function useProofSequence(enabled: boolean): ProofSequence {
  const reduced = useReducedMotion();
  const still = !enabled || reduced;
  const [playId, setPlayId] = useState(0);
  // The phase is remembered with the play it belongs to, so a replay starts from "red" without a reset.
  const [timed, setTimed] = useState<{ playId: number; phase: SequencePhase }>({ playId: 0, phase: "red" });
  const [paused, setPaused] = useState(() => typeof document !== "undefined" && document.hidden);

  useEffect(() => {
    const onVisibility = () => setPaused(document.hidden);
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  useEffect(() => {
    if (still) return;
    let elapsed = 0;
    let frame = 0;
    let last = performance.now();
    const tick = (now: number) => {
      elapsed += Math.min(now - last, 100);
      last = now;
      const next: SequencePhase = elapsed >= PHASE_AT.verified ? "verified" : elapsed >= PHASE_AT.after ? "after" : elapsed >= PHASE_AT.sweeping ? "sweeping" : "red";
      setTimed((cur) => (cur.playId === playId && cur.phase === next ? cur : { playId, phase: next }));
      if (elapsed < SWEEP_MS) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [still, playId]);

  const replay = useCallback(() => setPlayId((n) => n + 1), []);
  const phase: SequencePhase = still ? "verified" : timed.playId === playId ? timed.phase : "red";
  return { phase, playId, paused, still, replay };
}
