import { memo, useMemo, type CSSProperties } from "react";
import { COLS, ROWS, buildCells, type GridCell, type SequencePhase } from "../lib/grid";

/**
 * The hero's grid of tests. Decorative (aria-hidden): the proof panel beside it says the same in words.
 * Every column is a red layer with a green layer on top. CSS animates the layers as a whole (opacity only,
 * 22 compositor animations), so the sweep costs almost nothing per frame and there is no per-frame
 * JavaScript. The mode attribute drives it:
 *   "play"  the one sequence: columns appear red, then sweep to green
 *   "done"  the finished frame (reduced motion, the background off, or after the sequence)
 *   "idle"  neutral cells (no real run to show)
 */
export type GridMode = "play" | "done" | "idle";

export const TestGrid = memo(function TestGrid({ mode, paused, phase }: { mode: GridMode; paused: boolean; phase?: SequencePhase }) {
  const columns = useMemo(() => {
    const byColumn: GridCell[][] = Array.from({ length: COLS }, () => []);
    for (const cell of buildCells()) byColumn[cell.col]!.push(cell);
    return byColumn;
  }, []);
  return (
    <div className="test-grid" data-mode={mode} data-paused={paused ? "true" : "false"} data-phase={phase} aria-hidden="true"
      style={{ "--cols": COLS, "--rows": ROWS } as CSSProperties}>
      {columns.map((cells, col) => (
        <div key={col} className="grid-col" data-col={col}
          style={{ "--appear": `${cells[0]!.appearMs}ms`, "--sweep": `${cells[0]!.sweepMs}ms` } as CSSProperties}>
          <div className="col-cells col-red">
            {cells.map((c) => <span key={c.row} className={c.hollow ? "cell is-hollow" : "cell"} />)}
          </div>
          <div className="col-cells col-green">
            {cells.map((c) => <span key={c.row} className={c.hollow ? "cell is-hollow" : "cell"} />)}
          </div>
        </div>
      ))}
    </div>
  );
});
