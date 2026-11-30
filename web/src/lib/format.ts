import type { Run, RunStatus } from "../api/types";

const NUM = new Intl.NumberFormat("en-US");
const DATE = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });

export const num = (n: number | null | undefined): string => (n === null || n === undefined ? "–" : NUM.format(n));

/** 182 -> "3:02", 3723 -> "1:02:03". */
export function duration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return "–";
  const s = Math.max(0, Math.round(seconds));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  const pad = (x: number) => String(x).padStart(2, "0");
  return h ? `${h}:${pad(m)}:${pad(r)}` : `${m}:${pad(r)}`;
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "–";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "–" : DATE.format(d);
}

export function day(iso: string | null | undefined): string {
  if (!iso) return "–";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : DAY.format(d);
}

/** Seconds from `from` to `to`. */
export function secondsBetween(from: string, to: string): number {
  return (new Date(to).getTime() - new Date(from).getTime()) / 1000;
}

export function pct(part: number, whole: number): string {
  return whole ? `${Math.round((part / whole) * 100)}%` : "–";
}

export const STATUS_LABEL: Record<RunStatus, string> = {
  queued: "Queued",
  running: "Running",
  succeeded: "Finished",
  failed: "Failed",
  cancelled: "Cancelled",
};

export interface IssueRef {
  owner: string;
  repo: string;
  number: string;
}

export function parseIssueUrl(url: string): IssueRef | null {
  const m = url.match(/^https:\/\/github\.com\/([^/\s]+)\/([^/\s]+)\/issues\/(\d+)\/?$/);
  return m ? { owner: m[1]!, repo: m[2]!, number: m[3]! } : null;
}

/** "https://github.com/python-semver/python-semver.git" -> "python-semver/python-semver". */
export function shortRepo(url: string): string {
  return url.replace(/^https:\/\/github\.com\//, "").replace(/\.git$/, "");
}

/** How a run's source reads in lists: the case id, the issue reference, or the toy example. */
export function sourceLabel(run: Pick<Run, "source_type" | "source">): string {
  if (run.source_type === "issue_url") {
    const ref = parseIssueUrl(run.source);
    return ref ? `${ref.owner}/${ref.repo}#${ref.number}` : run.source;
  }
  if (run.source_type === "local") return run.source === "toy" ? "Toy example" : run.source;
  return run.source;
}

export const humanize = (s: string | null | undefined): string => {
  if (!s) return "–";
  const t = s.replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
};
