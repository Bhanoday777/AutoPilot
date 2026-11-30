/** A small unified-diff parser for `git diff` output (what the agent's runs save). */

export type LineKind = "add" | "del" | "ctx" | "note";

export interface DiffLine {
  kind: LineKind;
  oldNo: number | null;
  newNo: number | null;
  text: string;
}

export interface Hunk {
  header: string;
  /** The text after the second @@ (often the enclosing function). */
  section: string;
  lines: DiffLine[];
}

export interface DiffFile {
  path: string;
  oldPath: string | null;
  change: "added" | "deleted" | "modified" | "renamed";
  binary: boolean;
  hunks: Hunk[];
  additions: number;
  deletions: number;
}

const HUNK = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@ ?(.*)$/;

export function parseDiff(text: string): DiffFile[] {
  const files: DiffFile[] = [];
  let file: DiffFile | null = null;
  let hunk: Hunk | null = null;
  let oldNo = 0;
  let newNo = 0;

  for (const raw of text.replace(/\r\n/g, "\n").split("\n")) {
    if (raw.startsWith("diff --git ")) {
      const m = raw.match(/^diff --git a\/(.+) b\/(.+)$/);
      file = { path: m?.[2] ?? raw.slice(11), oldPath: null, change: "modified", binary: false, hunks: [], additions: 0, deletions: 0 };
      files.push(file);
      hunk = null;
      continue;
    }
    if (!file) continue;
    if (!hunk) {
      if (raw.startsWith("new file")) file.change = "added";
      else if (raw.startsWith("deleted file")) file.change = "deleted";
      else if (raw.startsWith("rename from ")) {
        file.oldPath = raw.slice(12);
        file.change = "renamed";
      } else if (raw.startsWith("Binary files")) file.binary = true;
    }
    const h = raw.match(HUNK);
    if (h) {
      oldNo = Number(h[1]);
      newNo = Number(h[2]);
      hunk = { header: raw, section: h[3] ?? "", lines: [] };
      file.hunks.push(hunk);
      continue;
    }
    if (!hunk) continue;
    if (raw.startsWith("+")) {
      hunk.lines.push({ kind: "add", oldNo: null, newNo: newNo++, text: raw.slice(1) });
      file.additions += 1;
    } else if (raw.startsWith("-")) {
      hunk.lines.push({ kind: "del", oldNo: oldNo++, newNo: null, text: raw.slice(1) });
      file.deletions += 1;
    } else if (raw.startsWith(" ")) {
      hunk.lines.push({ kind: "ctx", oldNo: oldNo++, newNo: newNo++, text: raw.slice(1) });
    } else if (raw.startsWith("\\")) {
      hunk.lines.push({ kind: "note", oldNo: null, newNo: null, text: raw.slice(2) });
    }
  }
  return files;
}

/** File extension to a Shiki language id we bundle; anything else is shown as plain text. */
export function languageFor(path: string): "python" | null {
  return /\.(py|pyi)$/i.test(path) ? "python" : null;
}
