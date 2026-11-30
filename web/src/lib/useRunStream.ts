import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useReducer, useRef, useState } from "react";
import { api } from "../api/client";
import { keys } from "../api/queries";
import { type Connection, type EventSourceLike, initialStream, openRunStream, reduceStream, type StreamEvent } from "./stream";

/**
 * Follows a run live over SSE. The stream replays the run's history first, then new events; when it
 * ends, the run, its steps, diff and verification are refetched so the page shows the final state.
 */
export function useRunStream(runId: string, enabled: boolean, create?: (url: string) => EventSourceLike) {
  const [state, dispatch] = useReducer(reduceStream, initialStream);
  const [connection, setConnection] = useState<Connection>("connecting");
  const lastId = useRef(0);
  const qc = useQueryClient();

  useEffect(() => {
    if (!enabled) return;
    lastId.current = 0;
    const stop = openRunStream({
      url: (after) => api.eventsUrl(runId, after),
      lastId: () => lastId.current,
      onConnection: setConnection,
      create,
      onEvent: (event: StreamEvent) => {
        if (event.kind !== "end" && event.id > lastId.current) lastId.current = event.id;
        dispatch(event);
        if (event.kind === "status") void qc.invalidateQueries({ queryKey: keys.run(runId), exact: true });
        if (event.kind === "end") {
          void qc.invalidateQueries({ queryKey: keys.run(runId) });
          void qc.invalidateQueries({ queryKey: ["runs"] });
        }
      },
    });
    return stop;
  }, [runId, enabled, qc, create]);

  return { ...state, connection };
}
