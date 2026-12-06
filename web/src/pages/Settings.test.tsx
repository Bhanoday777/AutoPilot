import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { getBackground } from "../config";
import { Settings } from "./Settings";

describe("Settings: animated background", () => {
  beforeEach(() => window.localStorage.clear());

  it("is on by default and switches off and on", () => {
    render(<Settings />);
    const toggle = screen.getByRole("switch", { name: /show the test grid/i });
    expect(toggle).toBeChecked();
    fireEvent.click(toggle);
    expect(toggle).not.toBeChecked();
    expect(getBackground()).toBe(false);
    fireEvent.click(toggle);
    expect(getBackground()).toBe(true);
  });
});
