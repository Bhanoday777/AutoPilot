import type { ReactNode } from "react";
import { sanitize } from "../lib/sanitize";

/**
 * A small, safe Markdown renderer for issue text and PR descriptions: headings, paragraphs, lists,
 * fenced code, block quotes, inline code, bold, italics and links. It builds React elements (never
 * HTML strings), so nothing in the text can inject markup; links are http(s) only.
 */

type Block =
  | { kind: "heading"; level: number; text: string }
  | { kind: "code"; lang: string; text: string }
  | { kind: "list"; ordered: boolean; items: string[] }
  | { kind: "quote"; text: string }
  | { kind: "para"; text: string };

export function parseBlocks(source: string): Block[] {
  const lines = source.replace(/\r\n/g, "\n").split("\n");
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i]!;
    const fence = line.match(/^\s*(```|~~~)\s*([\w+-]*)/);
    if (fence) {
      const body: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i]!.trimStart().startsWith(fence[1]!)) body.push(lines[i++]!);
      i += 1; // closing fence (or end of text)
      blocks.push({ kind: "code", lang: fence[2] ?? "", text: body.join("\n") });
      continue;
    }
    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      blocks.push({ kind: "heading", level: heading[1]!.length, text: heading[2]!.trim() });
      i += 1;
      continue;
    }
    const item = line.match(/^\s*([-*+]|\d+[.)])\s+(.*)$/);
    if (item) {
      const ordered = /\d/.test(item[1]!);
      const items: string[] = [];
      while (i < lines.length) {
        const m = lines[i]!.match(/^\s*([-*+]|\d+[.)])\s+(.*)$/);
        if (!m) break;
        items.push(m[2]!);
        i += 1;
      }
      blocks.push({ kind: "list", ordered, items });
      continue;
    }
    if (line.startsWith(">")) {
      const quote: string[] = [];
      while (i < lines.length && lines[i]!.startsWith(">")) quote.push(lines[i++]!.replace(/^>\s?/, ""));
      blocks.push({ kind: "quote", text: quote.join(" ") });
      continue;
    }
    if (!line.trim()) {
      i += 1;
      continue;
    }
    const para: string[] = [];
    while (i < lines.length && lines[i]!.trim() && !/^(#{1,6}\s|\s*```|\s*~~~|>|\s*([-*+]|\d+[.)])\s)/.test(lines[i]!)) {
      para.push(lines[i++]!.trim());
    }
    blocks.push({ kind: "para", text: para.join(" ") });
  }
  return blocks;
}

const INLINE = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\*[^*\s][^*]*\*|_[^_\s][^_]*_)|(\[[^\]]+\]\((https?:\/\/[^\s)]+)\))|(https?:\/\/[^\s<>()]+)/g;

export function Inline({ text }: { text: string }) {
  const out: ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(INLINE)) {
    const at = m.index ?? 0;
    if (at > last) out.push(text.slice(last, at));
    const [whole] = m;
    if (m[1]) out.push(<code key={at}>{whole.slice(1, -1)}</code>);
    else if (m[2]) out.push(<strong key={at}>{whole.slice(2, -2)}</strong>);
    else if (m[3]) out.push(<em key={at}>{whole.slice(1, -1)}</em>);
    else if (m[4]) {
      const label = whole.slice(1, whole.indexOf("]("));
      out.push(<a key={at} href={m[5]} target="_blank" rel="noreferrer noopener">{label}</a>);
    } else if (m[6]) out.push(<a key={at} href={whole} target="_blank" rel="noreferrer noopener">{whole}</a>);
    last = at + whole.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return <>{out}</>;
}

export function Markdown({ source }: { source: string }) {
  const blocks = parseBlocks(sanitize(source));
  return (
    <div className="markdown">
      {blocks.map((b, i) => {
        switch (b.kind) {
          case "heading": {
            // Inside a page the issue's own headings sit below the page's h2s.
            const Tag = (`h${Math.min(b.level + 2, 6)}`) as "h3" | "h4" | "h5" | "h6";
            return <Tag key={i}><Inline text={b.text} /></Tag>;
          }
          case "code":
            return <pre key={i} className="md-code"><code>{b.text}</code></pre>;
          case "list": {
            const Tag = b.ordered ? "ol" : "ul";
            return <Tag key={i}>{b.items.map((t, j) => <li key={j}><Inline text={t} /></li>)}</Tag>;
          }
          case "quote":
            return <blockquote key={i}><Inline text={b.text} /></blockquote>;
          default:
            return <p key={i}><Inline text={b.text} /></p>;
        }
      })}
    </div>
  );
}

