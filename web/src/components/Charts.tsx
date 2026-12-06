/**
 * Hand-built SVG bars. Every value is also written as text next to its bar, so the charts read
 * without colour and the SVGs are decorative (aria-hidden).
 */

export interface ShareRow {
  label: string;
  part: number;
  whole: number;
  /** Green only where the share is good news (resolved); neutral ink otherwise. */
  tone?: "ok" | "neutral";
}

/** "Resolved of scored" per row: a filled bar on a track. */
export function ShareBars({ rows, caption, partLabel = "resolved" }: { rows: ShareRow[]; caption: string; partLabel?: string }) {
  return (
    <figure className="chart">
      <figcaption>{caption}</figcaption>
      <dl className="bars">
        {rows.map((r) => {
          const w = r.whole ? (r.part / r.whole) * 100 : 0;
          return (
            <div className="bar-row" key={r.label}>
              <dt>{r.label}</dt>
              <dd>
                <svg className="bar-svg" viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true">
                  <rect className="bar-track" x="0" y="0" width="100" height="10" />
                  <rect className={r.tone === "neutral" ? "bar-fill-neutral" : "bar-fill-ok"} x="0" y="0" width={w} height="10" />
                </svg>
                <span className="bar-value">{r.part} of {r.whole} {partLabel}</span>
              </dd>
            </div>
          );
        })}
      </dl>
    </figure>
  );
}

export interface PairRow {
  label: string;
  a: number;
  b: number;
}

/** Two series side by side per row (e.g. baseline vs day6 counts per failure category). */
export function PairedBars({ rows, caption, aLabel, bLabel }: { rows: PairRow[]; caption: string; aLabel: string; bLabel: string }) {
  const max = Math.max(1, ...rows.flatMap((r) => [r.a, r.b]));
  return (
    <figure className="chart">
      <figcaption>
        {caption}
        <span className="legend" aria-hidden="true">
          <span className="swatch swatch-a" />{aLabel}
          <span className="swatch swatch-b" />{bLabel}
        </span>
      </figcaption>
      <dl className="bars">
        {rows.map((r) => (
          <div className="bar-row" key={r.label}>
            <dt>{r.label}</dt>
            <dd className="pair">
              <span className="pair-line">
                <svg className="bar-svg bar-thin" viewBox="0 0 100 6" preserveAspectRatio="none" aria-hidden="true">
                  <rect className="bar-a" x="0" y="0" width={(r.a / max) * 100} height="6" />
                </svg>
                <span className="bar-value"><span className="visually-hidden">{aLabel}: </span>{r.a}</span>
              </span>
              <span className="pair-line">
                <svg className="bar-svg bar-thin" viewBox="0 0 100 6" preserveAspectRatio="none" aria-hidden="true">
                  <rect className="bar-b" x="0" y="0" width={(r.b / max) * 100} height="6" />
                </svg>
                <span className="bar-value"><span className="visually-hidden">{bLabel}: </span>{r.b}</span>
              </span>
            </dd>
          </div>
        ))}
      </dl>
    </figure>
  );
}
