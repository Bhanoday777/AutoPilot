import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { RunMatrix } from "./RunMatrix";

describe("RunMatrix", () => {
  it("maps each step result to its colour", () => {
    const { container } = render(<RunMatrix trace="ewrfpd" budget={10} size="m" />);
    const has = (cls: string) => container.querySelectorAll(`rect.${cls}`).length;
    expect(has("rb-e")).toBe(1); // explore: neutral
    expect(has("rb-w")).toBe(1); // write
    expect(has("rb-refused")).toBe(1); // refused edit: outlined
    expect(has("rb-f")).toBe(1); // failing test: red
    expect(has("rb-p")).toBe(1); // passing test: green
    expect(has("rb-d")).toBe(1); // done
  });

  it("makes failing and passing steps the tallest columns", () => {
    const { container } = render(<RunMatrix trace="efpe" budget={4} size="m" />);
    const height = (cls: string) => Number(container.querySelector(`rect.${cls}`)!.getAttribute("height"));
    expect(height("rb-f")).toBe(height("rb-p"));
    expect(height("rb-f")).toBeGreaterThan(height("rb-e"));
  });

  it("leaves unused budget as thin empty slots and names itself in words", () => {
    const { container } = render(<RunMatrix trace="ep" budget={6} size="m" />);
    expect(container.querySelectorAll("rect.rb-empty")).toHaveLength(4);
    expect(container.querySelector("svg")).toHaveAttribute("aria-label");
  });
});
