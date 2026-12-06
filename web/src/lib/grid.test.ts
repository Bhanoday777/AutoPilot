import { describe, expect, it } from "vitest";
import { buildCells, CELL_MS, cellColour, COLS, PHASE_AT, reached, ROWS, SWEEP_MS } from "./grid";

describe("test grid model", () => {
  const cells = buildCells();

  it("is 22 by 16 cells", () => {
    expect(cells).toHaveLength(COLS * ROWS);
  });

  it("leaves about one cell in thirty hollow", () => {
    const hollow = cells.filter((c) => c.hollow).length;
    expect(hollow).toBeGreaterThan(cells.length / 60);
    expect(hollow).toBeLessThan(cells.length / 15);
  });

  it("is the same grid every time", () => {
    expect(buildCells()).toEqual(cells);
  });

  it("sweeps left to right and finishes within the sequence", () => {
    const meanDelay = (col: number) => {
      const column = cells.filter((c) => c.col === col);
      return column.reduce((sum, c) => sum + c.sweepMs, 0) / column.length;
    };
    for (let col = 1; col < COLS; col++) expect(meanDelay(col)).toBeGreaterThan(meanDelay(col - 1));
    expect(Math.max(...cells.map((c) => c.sweepMs)) + CELL_MS).toBeLessThanOrEqual(SWEEP_MS);
  });

  it("goes hidden, red, green, and leaves hollow cells hollow", () => {
    const solid = cells.find((c) => !c.hollow)!;
    expect(cellColour(solid, -1)).toBe("hidden");
    expect(cellColour(solid, solid.appearMs)).toBe("red");
    expect(cellColour(solid, SWEEP_MS)).toBe("green");
    const skipped = cells.find((c) => c.hollow)!;
    expect(cellColour(skipped, SWEEP_MS)).toBe("hollow");
  });

  it("orders the proof phases", () => {
    expect(PHASE_AT.verified).toBe(SWEEP_MS);
    expect(reached("after", "sweeping")).toBe(true);
    expect(reached("red", "after")).toBe(false);
  });
});
