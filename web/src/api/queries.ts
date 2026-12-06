import { keepPreviousData, QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DEMO } from "../config";
import { api, ApiError, type RunFilters } from "./client";
import type { CreateRun, Run } from "./types";
import { isTerminal } from "./types";

export function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: DEMO ? Infinity : 10_000,
        refetchOnWindowFocus: !DEMO,
        // Client errors (404, 409, 422) won't change on retry; network errors get two more tries.
        retry: (count, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2,
      },
    },
  });
}

export const keys = {
  health: ["health"] as const,
  runs: (f: RunFilters) => ["runs", f] as const,
  run: (id: string) => ["run", id] as const,
  steps: (id: string) => ["run", id, "steps"] as const,
  diff: (id: string) => ["run", id, "diff"] as const,
  verification: (id: string) => ["run", id, "verification"] as const,
  cases: ["cases"] as const,
  case: (id: string) => ["case", id] as const,
  evals: ["evals"] as const,
  eval: (name: string) => ["eval", name] as const,
  compare: (a: string, b: string) => ["compare", a, b] as const,
  manifest: ["demo-manifest"] as const,
};

/** Resolves to null instead of failing when the resource doesn't exist yet (diff/verification of a live run). */
async function orNull<T>(load: () => Promise<T>): Promise<T | null> {
  try {
    return await load();
  } catch (e) {
    if (e instanceof ApiError && (e.code === "not_ready" || e.code === "not_found" || e.code === "not_in_demo")) return null;
    throw e;
  }
}

/** Health, polled faster while a run is going so the top bar's route line starts and stops promptly. */
export const useHealth = () =>
  useQuery({
    queryKey: keys.health,
    queryFn: api.health,
    refetchInterval: (q) => (DEMO ? false : (q.state.data?.queue.running ?? 0) > 0 ? 5_000 : 15_000),
  });

/** Token use per provider (live only: the demo has no usage data). */
export const useUsage = () =>
  useQuery({ queryKey: ["usage"], queryFn: api.usage, enabled: !DEMO, refetchInterval: 60_000 });

/** The repo watcher (live only). */
export const useWatch = () =>
  useQuery({ queryKey: ["watch"], queryFn: api.watch, enabled: !DEMO, refetchInterval: 30_000 });

export const useRuns = (f: RunFilters, opts: { poll?: boolean } = {}) =>
  useQuery({
    queryKey: keys.runs(f),
    queryFn: () => api.runs(f),
    placeholderData: keepPreviousData,
    // While anything is queued or running, keep the list fresh.
    refetchInterval: (q) => (!DEMO && (opts.poll || q.state.data?.items.some((r) => !isTerminal(r.status))) ? 5_000 : false),
  });

/** While a run is unfinished its counters (tokens, LLM calls, elapsed) are refreshed every few seconds. */
export const useRun = (id: string) =>
  useQuery({
    queryKey: keys.run(id),
    queryFn: () => api.run(id),
    refetchInterval: (q) => (!DEMO && q.state.data && !isTerminal(q.state.data.status) ? 5_000 : false),
  });

export const useSteps = (id: string, enabled: boolean) =>
  useQuery({ queryKey: keys.steps(id), queryFn: () => api.steps(id), enabled });

export const useDiff = (id: string, enabled: boolean) =>
  useQuery({ queryKey: keys.diff(id), queryFn: () => orNull(() => api.diff(id)), enabled });

export const useVerification = (id: string, enabled: boolean) =>
  useQuery({ queryKey: keys.verification(id), queryFn: () => orNull(() => api.verification(id)), enabled });

export const useCases = () => useQuery({ queryKey: keys.cases, queryFn: api.cases, staleTime: 5 * 60_000 });
export const useCase = (id: string) => useQuery({ queryKey: keys.case(id), queryFn: () => api.case(id), enabled: !!id });
export const useEvals = () => useQuery({ queryKey: keys.evals, queryFn: api.evals, staleTime: 5 * 60_000 });
export const useEval = (name: string) => useQuery({ queryKey: keys.eval(name), queryFn: () => api.eval(name), enabled: !!name });
export const useCompare = (a: string, b: string, enabled = true) =>
  useQuery({ queryKey: keys.compare(a, b), queryFn: () => api.compare(a, b), enabled: enabled && !!a && !!b && a !== b });

/** In demo mode, the set of run ids that were exported (so links only point at runs that exist). */
export const useDemoRuns = () =>
  useQuery({
    queryKey: keys.manifest,
    enabled: DEMO,
    staleTime: Infinity,
    queryFn: async () => {
      const res = await fetch(`${import.meta.env.BASE_URL}demo/manifest.json`);
      const data = (await res.json()) as { runs: string[] };
      return new Set(data.runs);
    },
  });

export function useCreateRun() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: CreateRun) => api.createRun(body),
    onSuccess: (run: Run) => {
      qc.setQueryData(keys.run(run.id), run);
      void qc.invalidateQueries({ queryKey: ["runs"] });
    },
  });
}

export function useCancelRun(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.cancel(id),
    onSuccess: (run: Run) => qc.setQueryData(keys.run(id), run),
  });
}

export function usePullRequest(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (open: boolean) => api.pr(id, open),
    onSuccess: (pr) => {
      if (pr.opened) void qc.invalidateQueries({ queryKey: keys.run(id) });
    },
  });
}
