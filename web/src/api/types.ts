import type { components } from "./schema";

type Schemas = components["schemas"];

export type Run = Schemas["RunOut"];
export type RunList = Schemas["RunList"];
export type RunStatus = Run["status"];
export type Step = Schemas["StepOut"];
export type Diff = Schemas["DiffOut"];
export type Verification = Schemas["VerificationOut"];
export type Check = Schemas["CheckOut"];
export type Health = Schemas["HealthOut"];
export type PullRequest = Schemas["PROut"];
export type Case = Schemas["CaseOut"];
export type EvalSummary = Schemas["EvalSummaryOut"];
export type Eval = Schemas["EvalOut"];
export type Compare = Schemas["CompareOut"];
/** The request body; fields with server defaults (max_steps 25, attempts 1) may be left out. */
export type CreateRun = Omit<Schemas["CreateRun"], "max_steps" | "attempts"> &
  Partial<Pick<Schemas["CreateRun"], "max_steps" | "attempts">>;
export type Usage = Schemas["UsageOut"];
export type Watch = Schemas["WatchOut"];
export type Provider = NonNullable<CreateRun["provider"]>;

export type Verdict = "verified" | "unverified" | "rejected";

/** Shapes inside the loosely typed (dict) fields of the eval and case responses. */
export interface EvalCase {
  case_id: string;
  difficulty: string | null;
  category: string | null;
  verdict: string | null;
  steps: number | null;
  tokens: number | null;
  seconds: number | null;
  run_id: string | null;
  note: string | null;
  trace?: string;
}

export interface CaseResult {
  eval: string;
  category: string | null;
  verdict: string | null;
  steps: number | null;
  tokens: number | null;
  run_id: string | null;
  trace?: string;
}

export type ChangeCode = "newly_resolved" | "regressed" | "still_resolved" | "still_unresolved" | "excluded" | "not_run";

export interface CompareSide {
  category: string | null;
  verdict: string | null;
  steps: number | null;
  tokens: number | null;
  seconds: number | null;
  difficulty: string | null;
  trace?: string;
}

export interface CompareCase {
  case_id: string;
  difficulty: string | null;
  change: ChangeCode;
  a: CompareSide | null;
  b: CompareSide | null;
}

export interface CompareCategory {
  category: string;
  a: number;
  b: number;
}

/** SSE payloads (not part of the OpenAPI schema). */
export interface StatusPayload {
  status: RunStatus;
  verdict: string | null;
  steps: number;
  error: string | null;
  cancel_requested: boolean;
  waiting?: string | null;
  attempt?: number;
  attempts?: number;
}

export interface EndPayload {
  status: RunStatus;
  last_event_id: number;
}

export const TERMINAL: readonly RunStatus[] = ["succeeded", "failed", "cancelled"];
export const isTerminal = (status: RunStatus): boolean => TERMINAL.includes(status);
