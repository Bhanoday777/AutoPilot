import { Check, Flag, Minus, X } from "lucide-react";
import { Fragment, memo, useEffect, useRef } from "react";
import { duration, secondsBetween } from "../lib/format";
import { sanitize } from "../lib/sanitize";
import { argSummary, outcome, stepText, toolLabel, type OutcomeKind } from "../lib/steps";
import type { TimelineStep } from "../lib/stream";

const OUTCOME_ICON: Record<OutcomeKind, typeof Check> = {
  pass: Check, fail: X, error: X, info: Minus, finish: Flag, none: Minus,
};
const OUTCOME_WORD: Record<OutcomeKind, string> = {
  pass: "Passed", fail: "Failed", error: "Refused", info: "Result", finish: "Finished", none: "Result",
};

interface RowProps {
  step: TimelineStep;
  position: number;
  startedAt: string | null;
  selected: boolean;
  expanded: boolean;
  latest: boolean;
  onSelect: (position: number) => void;
  onToggle: (key: string) => void;
}

function EditDetails({ step }: { step: TimelineStep }) {
  const a = step.args as Record<string, unknown>;
  if (step.tool === "edit_file" && typeof a.old_str === "string" && typeof a.new_str === "string") {
    return (
      <div className="mini-diff mono" aria-label="Edit">
        {a.old_str.split("\n").map((l, i) => <div key={`o${i}`} className="d-del"><span aria-hidden="true">-</span>{sanitize(l)}</div>)}
        {a.new_str.split("\n").map((l, i) => <div key={`n${i}`} className="d-add"><span aria-hidden="true">+</span>{sanitize(l)}</div>)}
      </div>
    );
  }
  if (step.tool === "create_file" && typeof a.content === "string") {
    return <pre className="result" aria-label="New file contents">{sanitize(a.content)}</pre>;
  }
  if (step.tool === "run_command" && typeof a.command === "string") {
    return <pre className="result" aria-label="Command">$ {sanitize(a.command)}</pre>;
  }
  return null;
}

const StepRow = memo(function StepRow({ step, position, startedAt, selected, expanded, latest, onSelect, onToggle }: RowProps) {
  const o = outcome(step);
  const Icon = OUTCOME_ICON[o.kind];
  const text = stepText(step);
  const offset = startedAt ? duration(secondsBetween(startedAt, step.timestamp)) : "";
  const bodyId = `step-body-${step.key}`;
  const tone = o.kind === "pass" ? "ok" : o.kind === "fail" || o.kind === "error" ? "bad" : "neutral";

  return (
    <li className={`step${selected ? " is-selected" : ""}${latest ? " is-latest" : ""}`} data-position={position}
      aria-current={selected ? "step" : undefined}>
      <span className="step-node mono" aria-hidden="true">{position}</span>
      <span className="step-time mono">{offset}</span>
      <div className="step-entry">
        <button type="button" className="step-call" aria-expanded={expanded} aria-controls={bodyId}
          onClick={() => {
            onSelect(position);
            onToggle(step.key);
          }}>
          <span className="visually-hidden">Step {position}: </span>
          <span className="step-tool">{toolLabel(step)}</span>
          <span className="step-args mono">{sanitize(argSummary(step))}</span>
        </button>
        <p className={`step-out tone-${tone}`}>
          <Icon className="icon" aria-hidden="true" strokeWidth={2.25} />
          <span className="visually-hidden">{OUTCOME_WORD[o.kind]}: </span>
          <span>{o.text}</span>
        </p>
        {expanded ? (
          <div className="step-body" id={bodyId}>
            {text ? <p className="step-text">{text}</p> : null}
            <EditDetails step={step} />
            {step.result ? <pre className="result" tabIndex={0} aria-label={`Output of step ${position}`}>{sanitize(step.result)}</pre> : null}
          </div>
        ) : null}
      </div>
    </li>
  );
});

export interface TimelineProps {
  steps: TimelineStep[];
  startedAt: string | null;
  selected: number | null;
  expanded: ReadonlySet<string>;
  onSelect: (position: number) => void;
  onToggle: (key: string) => void;
  /** Live runs: the newest step carries the magenta marker and a waiting row follows it. */
  live?: boolean;
  waitingLabel?: string;
  /** Keep the newest step in view as steps arrive. */
  follow?: boolean;
  /** Runs with several attempts: how many were asked for, and which one was kept (when finished). */
  attempts?: number;
  keptAttempt?: number | null;
}

export function Timeline({ steps, startedAt, selected, expanded, onSelect, onToggle, live = false, waitingLabel, follow = false,
  attempts = 1, keptAttempt = null }: TimelineProps) {
  const list = useRef<HTMLOListElement>(null);

  useEffect(() => {
    if (!follow || !list.current) return;
    const last = list.current.querySelector<HTMLElement>("li.step:last-of-type");
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    last?.scrollIntoView?.({ block: "nearest", behavior: reduce ? "auto" : "smooth" });
  }, [steps.length, follow]);

  useEffect(() => {
    if (selected === null || !list.current || follow) return;
    list.current.querySelector<HTMLElement>(`li[data-position="${selected}"]`)?.scrollIntoView?.({ block: "nearest" });
  }, [selected, follow]);

  return (
    <ol className={`timeline${live ? " is-live" : ""}`} ref={list}>
      {steps.map((step, i) => {
        const attempt = step.attempt ?? 1;
        const startsAttempt = attempts > 1 && (i === 0 || (steps[i - 1]!.attempt ?? 1) !== attempt);
        return (
          <Fragment key={step.key}>
            {startsAttempt ? (
              <li className="attempt-divider">
                <span className="attempt-name">Attempt {attempt} of {attempts}</span>
                <span className="muted">
                  {attempt > 1 ? " A fresh sandbox, starting over." : ""}
                  {keptAttempt === attempt ? " This is the fix that was kept." : ""}
                </span>
              </li>
            ) : null}
            <StepRow step={step} position={i + 1} startedAt={startedAt} selected={selected === i + 1}
              expanded={expanded.has(step.key)} latest={live && i === steps.length - 1} onSelect={onSelect} onToggle={onToggle} />
          </Fragment>
        );
      })}
      {waitingLabel ? (
        <li className="step step-waiting" aria-hidden="true">
          <span className="step-node" />
          <span className="step-time" />
          <div className="step-entry"><p className="step-out">{waitingLabel}</p></div>
        </li>
      ) : null}
    </ol>
  );
}
