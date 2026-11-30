import { useEffect, useState } from "react";

/** One highlighted token: text plus a CSS colour (a var(--shiki-…) reference) and font style flags. */
export interface Token {
  content: string;
  color?: string;
  fontStyle?: number;
}

type Highlighter = { codeToTokensBase: (code: string, opts: { lang: string; theme: string }) => Token[][] };

let loading: Promise<Highlighter> | null = null;

/** Loads Shiki on first use only (its own chunk), with just the Python grammar and a CSS-variable theme. */
function loadHighlighter(): Promise<Highlighter> {
  loading ??= (async () => {
    const [{ createHighlighterCore, createCssVariablesTheme }, { createJavaScriptRegexEngine }, python] = await Promise.all([
      import("shiki/core"),
      import("shiki/engine/javascript"),
      import("shiki/langs/python.mjs"),
    ]);
    const theme = createCssVariablesTheme({ name: "autopilot", variablePrefix: "--shiki-", fontStyle: true });
    const hl = await createHighlighterCore({ themes: [theme], langs: [python.default], engine: createJavaScriptRegexEngine() });
    return hl as unknown as Highlighter;
  })();
  return loading;
}

/**
 * Tokenises lines of code. Returns null until Shiki has loaded (callers render plain text meanwhile),
 * and stays null for languages we don't bundle.
 */
export function useHighlightedLines(lines: string[], lang: string | null): Token[][] | null {
  const [tokens, setTokens] = useState<{ source: string; lines: Token[][] } | null>(null);
  const source = lines.join("\n");

  useEffect(() => {
    if (!lang || !source) return;
    let alive = true;
    loadHighlighter()
      .then((hl) => {
        if (alive) setTokens({ source, lines: hl.codeToTokensBase(source, { lang, theme: "autopilot" }) });
      })
      .catch(() => {
        // Highlighting is an enhancement; plain text stays on screen.
      });
    return () => {
      alive = false;
    };
  }, [source, lang]);

  return tokens && tokens.source === source ? tokens.lines : null;
}
