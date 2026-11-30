import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../api/client";

/** Grey bars in the shape of the content that is loading. */
export function Skeleton({ lines = 3, label = "Loading" }: { lines?: number; label?: string }) {
  return (
    <div className="skeleton" role="status" aria-live="polite">
      <span className="visually-hidden">{label}…</span>
      {Array.from({ length: lines }, (_, i) => (
        <span key={i} className="skeleton-line" style={{ width: `${92 - ((i * 23) % 40)}%` }} aria-hidden="true" />
      ))}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <p className="empty-title">{title}</p>
      {children ? <div className="empty-body">{children}</div> : null}
    </div>
  );
}

/** Says what went wrong and what to do next. */
export function ErrorState({ error, onRetry, what = "this" }: { error: unknown; onRetry?: () => void; what?: string }) {
  const api = error instanceof ApiError ? error : null;
  const message = api ? api.message : `Couldn't load ${what}.`;
  return (
    <div className="error-state" role="alert">
      <p className="error-title">Couldn't load {what}</p>
      <p className="error-message">{message}</p>
      <div className="error-actions">
        {onRetry && api?.code !== "not_in_demo" && api?.status !== 404 ? (
          <button type="button" className="btn" onClick={onRetry}>Try again</button>
        ) : null}
        {api?.code === "unreachable" || api?.code === "no_token" ? <Link to="/settings">Open settings</Link> : null}
      </div>
    </div>
  );
}
