/**
 * The test grid: 22 columns by 16 rows of small cells. Each is a "test" that starts red and is swept to
 * green, left to right. Everything here is pure, so the timings and the hollow ("skipped") cells are
 * unit-tested without a browser. The browser animates one layer per column, not one per cell, so the whole
 * sequence is 22 compositor animations instead of hundreds.
 */

export const COLS = 22;
export const ROWS = 16;

/** The whole sequence: cells appear red, then sweep to green, then stop. */
export const APPEAR_MS = 500;
export const SWEEP_MS = 2600;
/** How long one cell takes to turn green. The last cell starts at SWEEP_MS - CELL_MS. */
export const CELL_MS = 280;

export type SequencePhase = "red" | "sweeping" | "after" | "verified";

/** When each phase starts, in ms from the start of the sequence. */
export const PHASE_AT: Record<SequencePhase, number> = { red: 0, sweeping: APPEAR_MS, after: 1700, verified: SWEEP_MS };
export const PHASE_ORDER: readonly SequencePhase[] = ["red", "sweeping", "after", "verified"];

export const reached = (phase: SequencePhase, at: SequencePhase): boolean => PHASE_ORDER.indexOf(phase) >= PHASE_ORDER.indexOf(at);

/** A small stable hash in [0, 1), so the same cell always gets the same jitter. */
export function noise(col: number, row: number, salt = 0): number {
  let h = (col * 374761393 + row * 668265263 + salt * 2147483647) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  h ^= h >>> 16;
  return (h >>> 0) / 4294967296;
}

/** About 1 cell in 30 stays hollow, like a skipped test. */
export function isHollow(col: number, row: number): boolean {
  return noise(col, row, 7) < 1 / 30;
}

/** Delay before a column starts turning green: the sweep is staggered by column, left to right. */
export function sweepDelayMs(col: number): number {
  return Math.round(APPEAR_MS + (col / (COLS - 1)) * (SWEEP_MS - CELL_MS - APPEAR_MS));
}

/** Delay before a column appears (red): a quick wave, left to right. */
export function appearDelayMs(col: number): number {
  return Math.round((col / (COLS - 1)) * 200);
}

export interface GridCell {
  col: number;
  row: number;
  hollow: boolean;
  appearMs: number;
  sweepMs: number;
}

/** All cells in reading order (row by row). */
export function buildCells(): GridCell[] {
  const cells: GridCell[] = [];
  for (let row = 0; row < ROWS; row++) {
    for (let col = 0; col < COLS; col++) {
      cells.push({ col, row, hollow: isHollow(col, row), appearMs: appearDelayMs(col), sweepMs: sweepDelayMs(col) });
    }
  }
  return cells;
}

/** The colour of a cell at a moment in the sequence (used by tests and the static frame). */
export function cellColour(cell: GridCell, elapsedMs: number): "hidden" | "red" | "green" | "hollow" {
  if (cell.hollow) return elapsedMs >= cell.appearMs ? "hollow" : "hidden";
  if (elapsedMs < cell.appearMs) return "hidden";
  return elapsedMs >= cell.sweepMs + CELL_MS ? "green" : "red";
}
