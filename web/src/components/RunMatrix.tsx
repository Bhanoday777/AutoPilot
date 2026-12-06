/**
 * The run matrix: one column per agent step across the run's step budget, so a run's shape reads at a
 * glance. Short neutral = the agent read or searched, a taller grey = it edited, an outlined red box =
 * a guardrail refused the step, full-height red = a test failed, full-height green = a test passed,
 * dark = it finished, a flat dash = a step the run didn't use. A gap marks a new attempt.
 *
 * It is the same grid as the hero, one test per column: red means the bug is reproduced, green means the
 * fix is proven. The meaning is also written out in the accessible name.
 */

const LABEL: Record<string, string> = {
  e: "read or searched", w: "edited", r: "refused by a guardrail", f: "failing test runs",
  p: "passing test runs", d: "finished", n: "replies without a tool call",
};

export function describeTrace(trace: string, budget: number): string {
  const steps = trace.replace(/\|/g, "");
  const counts = new Map<string, number>();
  for (const c of steps) counts.set(c, (counts.get(c) ?? 0) + 1);
  const parts = ["e", "w", "r", "f", "p"].filter((k) => counts.get(k)).map((k) => `${counts.get(k)} ${LABEL[k]}`);
  const attempts = trace.split("|").length;
  return `${steps.length} of ${budget} steps${attempts > 1 ? ` over ${attempts} attempts` : ""}: ${parts.join(", ")}${counts.get("d") ? ", then finished" : ""}.`;
}

interface Size {
  w: number;
  gap: number;
  h: number;
}

const SIZES: Record<"s" | "m" | "l" | "xl", Size> = {
  s: { w: 6, gap: 2.5, h: 18 },
  m: { w: 8, gap: 3, h: 22 },
  l: { w: 12, gap: 4, h: 34 },
  xl: { w: 26, gap: 8, h: 56 },
};

const HEIGHT: Record<string, number> = { e: 0.32, n: 0.32, w: 0.58, r: 0.32, f: 1, p: 1, d: 0.58 };

/** Marks for one attempt's trace (no "|"), filling `slots` columns. `base` is the position of its first step. */
function marks(trace: string, slots: number, x0: number, { w, gap, h }: Size, base: number, selected: number | null, live: boolean): React.ReactNode[] {
  const out: React.ReactNode[] = [];
  const rx = Math.min(w / 3.2, 6);
  for (let i = 0; i < slots; i++) {
    const x = x0 + i * (w + gap);
    const k = trace[i];
    const key = `${x0}-${i}`;
    if (!k) {
      out.push(<rect key={key} className={i === trace.length && live ? "rb-next" : "rb-empty"} x={x} y={h - 2} width={w} height={2} rx={1} />);
      continue;
    }
    const height = h * (HEIGHT[k] ?? 0.32);
    const pick = selected === base + i + 1;
    if (k === "r") {
      out.push(<rect key={key} className="rb-refused" x={x + 0.75} y={h - height + 0.75} width={w - 1.5} height={height - 1.5} rx={rx} />);
    } else {
      out.push(<rect key={key} className={`rb-${k === "n" ? "e" : k}`} x={x} y={h - height} width={w} height={height} rx={rx} />);
    }
    if (pick) out.push(<rect key={`${key}-sel`} className="rb-selected" x={x - 1.5} y={h - height - 1.5} width={w + 3} height={height + 3} rx={rx + 1} />);
  }
  return out;
}

export function RunMatrix({ trace, budget, size = "m", live = false, scale = false, decorative = false, selected = null }: {
  trace: string;
  budget: number;
  size?: "s" | "m" | "l" | "xl";
  /** Marks the next slot while a run is in progress. */
  live?: boolean;
  /** Shows "1" and the budget under the matrix. */
  scale?: boolean;
  /** Hidden from screen readers (the legend, where text beside it says the same). */
  decorative?: boolean;
  /** The step (1-based) to outline: the selected one while replaying. */
  selected?: number | null;
}) {
  const sz = SIZES[size];
  const tries = trace ? trace.split("|") : [""];
  const slot = sz.w + sz.gap;
  const attemptGap = sz.w * 1.5;
  const nodes: React.ReactNode[] = [];
  let x = 0;
  let base = 0;
  tries.forEach((t, i) => {
    const last = i === tries.length - 1;
    // Earlier attempts show only the steps they used; the last one shows the remaining budget too.
    const slots = last ? Math.max(budget, t.length) : t.length;
    nodes.push(...marks(t, slots, x, sz, base, selected, live && last));
    x += slots * slot + (last ? 0 : attemptGap);
    base += t.length;
  });
  const width = Math.max(x - sz.gap, 1);
  const height = sz.h + (scale ? 18 : 0);
  return (
    <svg className={`matrix matrix-${size}`} viewBox={`0 0 ${width} ${height}`} width={width} height={height}
      {...(decorative ? { "aria-hidden": true } : { role: "img", "aria-label": describeTrace(trace, budget) })}>
      {nodes}
      {scale ? (
        <>
          <text className="rb-scale" x={0} y={sz.h + 14}>step 1</text>
          <text className="rb-scale" x={width} y={sz.h + 14} textAnchor="end">step {budget}</text>
        </>
      ) : null}
    </svg>
  );
}

/** What each mark means; shown once next to run lists. */
export function MatrixLegend() {
  const items: [string, string][] = [["e", "read or search"], ["w", "edit"], ["r", "refused"], ["f", "test fails"], ["p", "test passes"], ["d", "finished"]];
  return (
    <ul className="matrix-legend" aria-label="Run matrix marks">
      {items.map(([k, label]) => (
        <li key={k}><RunMatrix trace={k} budget={1} size="s" decorative />{label}</li>
      ))}
    </ul>
  );
}
