import { useMemo } from "react";
import { type DiffFile, languageFor, parseDiff } from "../lib/diff";
import { useHighlightedLines, type Token } from "../lib/highlight";
import { sanitize } from "../lib/sanitize";

const CHANGE_LABEL: Record<DiffFile["change"], string> = {
  added: "New file", deleted: "Deleted", modified: "Modified", renamed: "Renamed",
};

function Code({ text, tokens }: { text: string; tokens: Token[] | undefined }) {
  if (!tokens) return <>{text}</>;
  return (
    <>
      {tokens.map((t, i) => (
        <span key={i} style={{ color: t.color, fontStyle: t.fontStyle && t.fontStyle & 1 ? "italic" : undefined }}>{t.content}</span>
      ))}
    </>
  );
}

function FileDiff({ file }: { file: DiffFile }) {
  const lines = useMemo(() => file.hunks.flatMap((h) => h.lines.map((l) => sanitize(l.text))), [file]);
  const tokens = useHighlightedLines(lines, languageFor(file.path));
  let index = 0;

  return (
    <section className="diff-file" aria-label={`${file.path}, ${file.additions} added, ${file.deletions} removed`}>
      <header className="diff-file-head">
        <span className="mono diff-path">{file.oldPath ? `${file.oldPath} → ${file.path}` : file.path}</span>
        <span className="diff-meta">
          {CHANGE_LABEL[file.change]}
          <span className="mono"><span className="diff-plus">+{file.additions}</span> <span className="diff-minus">−{file.deletions}</span></span>
        </span>
      </header>
      {file.binary ? <p className="faint diff-note">Binary file, not shown.</p> : (
        <table className="diff mono">
          <tbody>
            {file.hunks.map((hunk, h) => [
              <tr key={`h${h}`} className="d-hunk">
                <td colSpan={4}>{hunk.section ? sanitize(hunk.section) : hunk.header}</td>
              </tr>,
              ...hunk.lines.map((line, n) => {
                const i = index++;
                if (line.kind === "note") {
                  return <tr key={`${h}-${n}`} className="d-note"><td colSpan={4}>{line.text}</td></tr>;
                }
                const sign = line.kind === "add" ? "+" : line.kind === "del" ? "−" : " ";
                return (
                  <tr key={`${h}-${n}`} className={`d-${line.kind}`}>
                    <td className="ln" aria-hidden="true">{line.oldNo ?? ""}</td>
                    <td className="ln" aria-hidden="true">{line.newNo ?? ""}</td>
                    <td className="sign" aria-hidden="true">{sign}</td>
                    <td className="code">
                      {line.kind !== "ctx" ? <span className="visually-hidden">{line.kind === "add" ? "Added: " : "Removed: "}</span> : null}
                      <Code text={lines[i] ?? ""} tokens={tokens?.[i]} />
                    </td>
                  </tr>
                );
              }),
            ])}
          </tbody>
        </table>
      )}
    </section>
  );
}

export function DiffView({ diff, exclude }: { diff: string; exclude?: (path: string) => boolean }) {
  const files = useMemo(() => parseDiff(diff).filter((f) => !exclude?.(f.path)), [diff, exclude]);
  if (!files.length) return <p className="faint">No changes.</p>;
  return (
    <div className="diff-view">
      {files.map((f) => <FileDiff key={f.path} file={f} />)}
    </div>
  );
}
