import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Markdown, parseBlocks } from "./Markdown";

describe("Markdown", () => {
  it("parses headings, lists, fenced code, quotes and paragraphs", () => {
    const blocks = parseBlocks("### Situation\n\nSome text\ncontinues.\n\n- one\n- two\n\n```python\nx = 1\n```\n> quoted");
    expect(blocks.map((b) => b.kind)).toEqual(["heading", "para", "list", "code", "quote"]);
    expect(blocks[1]).toEqual({ kind: "para", text: "Some text continues." });
    expect(blocks[3]).toEqual({ kind: "code", lang: "python", text: "x = 1" });
  });

  it("renders inline code, bold and safe links", () => {
    render(<Markdown source={"Use `median()` **now**, see [the docs](https://example.com/a) or https://example.com/b"} />);
    expect(screen.getByText("median()").tagName).toBe("CODE");
    expect(screen.getByText("now").tagName).toBe("STRONG");
    const link = screen.getByRole("link", { name: "the docs" });
    expect(link).toHaveAttribute("href", "https://example.com/a");
    expect(link).toHaveAttribute("rel", "noreferrer noopener");
  });

  it("never turns text into markup or unsafe links", () => {
    const { container } = render(<Markdown source={'<img src=x onerror="alert(1)"> [x](javascript:alert(1)) <script>bad()</script>'} />);
    expect(container.querySelector("img, script")).toBeNull();
    expect(container.querySelector('a[href^="javascript"]')).toBeNull();
    expect(container.textContent).toContain("<script>bad()</script>");
  });

  it("removes absolute local paths and tokens like everything else the API returns", () => {
    const { container } = render(<Markdown source={"Traceback in C:\\Users\\someone\\proj\\a.py with ghp_abcdefghijklmnop"} />);
    expect(container.textContent).not.toContain("someone");
    expect(container.textContent).not.toContain("ghp_abc");
  });

  it("keeps an unclosed code fence as code", () => {
    expect(parseBlocks("```\nx = 1")).toEqual([{ kind: "code", lang: "", text: "x = 1" }]);
  });
});
