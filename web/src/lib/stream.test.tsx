import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Timeline } from "../components/Timeline";
import { FakeEventSource, makeStep } from "../test/fakes";
import { initialStream, openRunStream, reduceStream } from "./stream";
import { useRunStream } from "./useRunStream";

const running = { status: "running", verdict: null, steps: 0, error: null, cancel_requested: false } as const;

describe("reduceStream", () => {
  it("keeps steps in event order and ignores ids it has already seen", () => {
    let s = initialStream;
    s = reduceStream(s, { kind: "status", id: 1, data: running });
    s = reduceStream(s, { kind: "step", id: 2, data: makeStep(1) });
    s = reduceStream(s, { kind: "step", id: 3, data: makeStep(2) });
    s = reduceStream(s, { kind: "step", id: 2, data: makeStep(1) }); // replayed after a reconnect
    s = reduceStream(s, { kind: "step", id: 3, data: makeStep(2) });
    s = reduceStream(s, { kind: "step", id: 4, data: makeStep(2) }); // step numbers can repeat
    expect(s.steps.map((x) => x.key)).toEqual(["e2", "e3", "e4"]);
    expect(s.lastEventId).toBe(4);
    expect(s.status?.status).toBe("running");
  });

  it("records the end event", () => {
    const s = reduceStream(initialStream, { kind: "end", data: { status: "succeeded", last_event_id: 9 } });
    expect(s.end).toEqual({ status: "succeeded", last_event_id: 9 });
  });
});

describe("openRunStream", () => {
  beforeEach(() => {
    FakeEventSource.reset();
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  function start() {
    let last = 0;
    const events: unknown[] = [];
    const states: string[] = [];
    const stop = openRunStream({
      url: (after) => `/events?after=${after}`,
      lastId: () => last,
      onEvent: (e) => {
        if (e.kind !== "end") last = Math.max(last, e.id);
        events.push(e);
      },
      onConnection: (c) => states.push(c),
      create: (url) => new FakeEventSource(url),
      backoff: [100, 200],
    });
    return { events, states, stop };
  }

  it("reconnects after an error, resuming after the last event id", () => {
    const { states } = start();
    const first = FakeEventSource.latest();
    first.open();
    first.emit("step", makeStep(1), 5);
    first.fail();
    expect(first.closed).toBe(true);
    expect(states.at(-1)).toBe("reconnecting");
    vi.advanceTimersByTime(100);
    expect(FakeEventSource.opened).toHaveLength(2);
    expect(FakeEventSource.latest().url).toBe("/events?after=5");
  });

  it("closes on end and never reconnects afterwards", () => {
    const { states, events } = start();
    const es = FakeEventSource.latest();
    es.emit("end", { status: "succeeded", last_event_id: 3 });
    expect(es.closed).toBe(true);
    expect(states.at(-1)).toBe("ended");
    es.fail(); // a late error after end must not reopen the stream
    vi.advanceTimersByTime(10_000);
    expect(FakeEventSource.opened).toHaveLength(1);
    expect(events.at(-1)).toEqual({ kind: "end", data: { status: "succeeded", last_event_id: 3 } });
  });

  it("stop() closes the stream and cancels a pending reconnect", () => {
    const { stop } = start();
    FakeEventSource.latest().fail();
    stop();
    vi.advanceTimersByTime(10_000);
    expect(FakeEventSource.opened).toHaveLength(1);
  });

  it("ignores malformed event data", () => {
    const { events } = start();
    const es = FakeEventSource.latest();
    const raw = { data: "{not json", lastEventId: "4" } as MessageEvent<string>;
    (es as unknown as { listeners: Map<string, ((m: MessageEvent<string>) => void)[]> }).listeners.get("step")?.forEach((l) => l(raw));
    expect(events).toHaveLength(0);
  });
});

// ---- the hook and the timeline together ---------------------------------------------------------

const createFake = (url: string) => new FakeEventSource(url);

function LiveTimeline({ runId }: { runId: string }) {
  const stream = useRunStream(runId, true, createFake);
  return (
    <>
      <p data-testid="connection">{stream.connection}</p>
      <Timeline steps={stream.steps} startedAt="2026-11-07T15:23:00Z" selected={null} expanded={new Set()}
        onSelect={() => {}} onToggle={() => {}} live />
    </>
  );
}

function renderLive() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><LiveTimeline runId="r1" /></QueryClientProvider>);
}

const toolLines = () => screen.getAllByRole("listitem").map((li) => within(li).getByRole("button").textContent);

describe("live timeline over SSE", () => {
  beforeEach(() => {
    FakeEventSource.reset();
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  it("renders steps in order as they arrive", () => {
    renderLive();
    const es = FakeEventSource.latest();
    act(() => {
      es.open();
      es.emit("status", running, 1);
      es.emit("step", makeStep(1, { tool: "search_code", args: { pattern: "median" } }), 2);
      es.emit("step", makeStep(2), 3);
    });
    expect(toolLines()).toEqual(["Step 1: Searched the code for “median”", "Step 2: Read calc/file2.py (lines 1–200)"]);
    expect(screen.getByTestId("connection")).toHaveTextContent("open");
  });

  it("does not duplicate steps when a reconnect replays history", () => {
    renderLive();
    act(() => {
      const es = FakeEventSource.latest();
      es.emit("step", makeStep(1), 2);
      es.emit("step", makeStep(2), 3);
      es.fail();
    });
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    const second = FakeEventSource.latest();
    expect(second.url).toContain("after=3");
    act(() => {
      // a server that ignored ?after would resend everything; ids 2 and 3 must be dropped
      second.emit("step", makeStep(1), 2);
      second.emit("step", makeStep(2), 3);
      second.emit("step", makeStep(3), 4);
    });
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
  });

  it("closes the EventSource on end", () => {
    renderLive();
    const es = FakeEventSource.latest();
    act(() => es.emit("end", { status: "succeeded", last_event_id: 1 }));
    expect(es.closed).toBe(true);
    expect(screen.getByTestId("connection")).toHaveTextContent("ended");
  });

  it("closes the EventSource when the page unmounts", () => {
    const { unmount } = renderLive();
    const es = FakeEventSource.latest();
    unmount();
    expect(es.closed).toBe(true);
  });
});
