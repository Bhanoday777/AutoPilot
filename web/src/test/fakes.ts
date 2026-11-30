import type { Step } from "../api/types";
import type { EventSourceLike } from "../lib/stream";

/** A controllable EventSource: tests push events, errors and inspect what was opened and closed. */
export class FakeEventSource implements EventSourceLike {
  static opened: FakeEventSource[] = [];
  onopen: ((ev: Event) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  closed = false;
  private listeners = new Map<string, ((ev: MessageEvent<string>) => void)[]>();

  constructor(readonly url: string) {
    FakeEventSource.opened.push(this);
  }

  static reset(): void {
    FakeEventSource.opened = [];
  }

  static latest(): FakeEventSource {
    const es = FakeEventSource.opened.at(-1);
    if (!es) throw new Error("no EventSource opened");
    return es;
  }

  addEventListener(type: string, listener: (ev: MessageEvent<string>) => void): void {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  close(): void {
    this.closed = true;
  }

  open(): void {
    this.onopen?.(new Event("open"));
  }

  emit(type: string, data: unknown, id?: number): void {
    const msg = { data: JSON.stringify(data), lastEventId: id === undefined ? "" : String(id) } as MessageEvent<string>;
    for (const l of this.listeners.get(type) ?? []) l(msg);
  }

  fail(): void {
    this.onerror?.(new Event("error"));
  }
}

export function makeStep(number: number, overrides: Partial<Step> = {}): Step {
  return {
    number,
    timestamp: `2026-11-07T15:23:${String(number).padStart(2, "0")}Z`,
    provider: "groq",
    text: "",
    tool: "read_file",
    args: { path: `calc/file${number}.py`, line_start: 1, line_end: 200 },
    result: `calc/file${number}.py (lines 1-19 of 19)`,
    ok: true,
    attempt: 1,
    ...overrides,
  };
}
