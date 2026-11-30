import type { EndPayload, StatusPayload, Step } from "../api/types";

/** A step on the timeline; `key` is stable (the SSE event id, or the position for fetched steps). */
export type TimelineStep = Step & { key: string };

export interface StreamState {
  steps: TimelineStep[];
  status: StatusPayload | null;
  lastEventId: number;
  end: EndPayload | null;
}

export const initialStream: StreamState = { steps: [], status: null, lastEventId: 0, end: null };

export type StreamEvent =
  | { kind: "status"; id: number; data: StatusPayload }
  | { kind: "step"; id: number; data: Step }
  | { kind: "end"; data: EndPayload };

/**
 * Applies one event. Events at or below the last seen id are dropped, so a reconnect that replays
 * history never duplicates steps; steps keep server order (event ids only increase).
 */
export function reduceStream(state: StreamState, event: StreamEvent): StreamState {
  if (event.kind === "end") return { ...state, end: event.data };
  if (!Number.isFinite(event.id) || event.id <= state.lastEventId) return state;
  if (event.kind === "step") {
    return { ...state, lastEventId: event.id, steps: [...state.steps, { ...event.data, key: `e${event.id}` }] };
  }
  return { ...state, lastEventId: event.id, status: event.data };
}

export type Connection = "connecting" | "open" | "reconnecting" | "ended";

/** The part of EventSource this module uses; tests pass a fake. */
export interface EventSourceLike {
  onopen: ((ev: Event) => void) | null;
  onerror: ((ev: Event) => void) | null;
  addEventListener(type: string, listener: (ev: MessageEvent<string>) => void): void;
  close(): void;
}

export interface StreamOptions {
  /** URL to (re)connect to, resuming after the given event id. */
  url: (after: number) => string;
  /** The last event id already applied, read at every (re)connect. */
  lastId: () => number;
  onEvent: (event: StreamEvent) => void;
  onConnection: (state: Connection) => void;
  create?: (url: string) => EventSourceLike;
  /** Reconnect delays in ms; the last one repeats. */
  backoff?: number[];
}

const DEFAULT_BACKOFF = [1000, 2000, 4000, 8000, 15000];

/**
 * Opens a run's event stream. On an error it closes the EventSource and reconnects itself with
 * `?after=<last id>` (with backoff), so resuming never depends on the browser's own retry. On `end`
 * it closes for good: the server sends `end` once the run is finished, and reconnecting after that
 * would only replay the run. Returns a function that stops everything.
 */
export function openRunStream(opts: StreamOptions): () => void {
  const create = opts.create ?? ((url: string) => new EventSource(url) as unknown as EventSourceLike);
  const backoff = opts.backoff ?? DEFAULT_BACKOFF;
  let source: EventSourceLike | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let attempt = 0;
  let stopped = false;

  const parse = (raw: string): unknown => {
    try {
      return JSON.parse(raw);
    } catch {
      return null;
    }
  };

  const connect = (): void => {
    if (stopped) return;
    opts.onConnection(attempt === 0 ? "connecting" : "reconnecting");
    const es = create(opts.url(opts.lastId()));
    source = es;
    es.onopen = () => {
      attempt = 0;
      opts.onConnection("open");
    };
    for (const kind of ["status", "step"] as const) {
      es.addEventListener(kind, (msg) => {
        const data = parse(msg.data);
        if (data === null || stopped) return;
        opts.onEvent({ kind, id: Number(msg.lastEventId), data } as StreamEvent);
      });
    }
    es.addEventListener("end", (msg) => {
      if (stopped) return;
      stopped = true;
      es.close();
      opts.onEvent({ kind: "end", data: (parse(msg.data) ?? { status: "succeeded", last_event_id: 0 }) as EndPayload });
      opts.onConnection("ended");
    });
    es.onerror = () => {
      if (stopped) return;
      es.close();
      const delay = backoff[Math.min(attempt, backoff.length - 1)] ?? 15000;
      attempt += 1;
      opts.onConnection("reconnecting");
      timer = setTimeout(connect, delay);
    };
  };

  connect();
  return () => {
    stopped = true;
    if (timer) clearTimeout(timer);
    source?.close();
  };
}
