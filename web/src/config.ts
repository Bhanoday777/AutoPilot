import { useSyncExternalStore } from "react";

/** Demo mode is a static, read-only build that reads web/public/demo. */
export const DEMO = import.meta.env.MODE === "demo";
/**
 * Where the API is by default. Built, the app is served by the API itself (one URL), so it is this
 * page's own origin; under the Vite dev server it is the local API on port 8000.
 */
export const DEFAULT_API_URL = import.meta.env.DEV || typeof window === "undefined"
  ? "http://127.0.0.1:8000"
  : window.location.origin;

const KEY = { apiUrl: "autopilot.apiUrl", token: "autopilot.token", theme: "autopilot.theme", background: "autopilot.background" } as const;
const CHANGED = "autopilot:settings";

export type Theme = "system" | "light" | "dark";

/** localStorage can throw (private windows, blocked storage); every access is guarded. */
function readKey(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeKey(key: string, value: string | null): boolean {
  try {
    if (value === null || value === "") window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
    return true;
  } catch {
    return false;
  }
}

function announce(): void {
  window.dispatchEvent(new Event(CHANGED));
}

export function normalizeApiUrl(raw: string): string {
  return raw.trim().replace(/\/+$/, "");
}

export function getApiUrl(): string {
  if (DEMO) return "";
  return normalizeApiUrl(readKey(KEY.apiUrl) || DEFAULT_API_URL);
}

/** The API token never exists in the demo build: it is neither read nor stored. */
export function getToken(): string {
  if (DEMO) return "";
  return readKey(KEY.token) ?? "";
}

export class DemoReadOnlyError extends Error {
  constructor() {
    super("The demo is read-only. Run the app locally to start runs or open pull requests.");
    this.name = "DemoReadOnlyError";
  }
}

/**
 * Saves the API URL and, unless `token` is null (keep the saved one), the token.
 * Returns false when the browser refuses storage.
 */
export function saveConnection(apiUrl: string, token: string | null): boolean {
  if (DEMO) throw new DemoReadOnlyError();
  const url = normalizeApiUrl(apiUrl);
  let ok = writeKey(KEY.apiUrl, url === DEFAULT_API_URL ? null : url);
  if (token !== null) ok = writeKey(KEY.token, token.trim() || null) && ok;
  announce();
  return ok;
}

/**
 * Signs in from a link like http://127.0.0.1:8000/#token=... (what `autopilot serve --open` opens).
 * The fragment never reaches the server; it is stored, then removed from the address bar and history.
 * Returns whether a token was taken.
 */
export function consumeTokenFromHash(): boolean {
  if (DEMO) return false;
  const match = window.location.hash.match(/^#token=([A-Za-z0-9_-]{20,200})$/);
  if (!match) return false;
  writeKey(KEY.token, match[1]!);
  window.history.replaceState(null, "", window.location.pathname + window.location.search);
  announce();
  return true;
}

export function clearToken(): void {
  if (DEMO) return;
  writeKey(KEY.token, null);
  announce();
}

export function getTheme(): Theme {
  const t = readKey(KEY.theme);
  return t === "light" || t === "dark" ? t : "system";
}

export function setTheme(theme: Theme): void {
  writeKey(KEY.theme, theme === "system" ? null : theme);
  applyTheme(theme);
  announce();
}

/** The animated test grid behind the overview. On by default; stored as "off" when switched off. */
export function getBackground(): boolean {
  return readKey(KEY.background) !== "off";
}

export function setBackground(on: boolean): void {
  writeKey(KEY.background, on ? null : "off");
  announce();
}

export function applyTheme(theme: Theme): void {
  const root = document.documentElement;
  if (theme === "system") delete root.dataset.theme;
  else root.dataset.theme = theme;
}

function subscribe(onChange: () => void): () => void {
  window.addEventListener(CHANGED, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(CHANGED, onChange);
    window.removeEventListener("storage", onChange);
  };
}

export interface SettingsSnapshot {
  apiUrl: string;
  hasToken: boolean;
  theme: Theme;
  background: boolean;
}

let cached: SettingsSnapshot | null = null;
function snapshot(): SettingsSnapshot {
  const next = { apiUrl: getApiUrl(), hasToken: getToken() !== "", theme: getTheme(), background: getBackground() };
  if (cached && cached.apiUrl === next.apiUrl && cached.hasToken === next.hasToken && cached.theme === next.theme
    && cached.background === next.background) {
    return cached;
  }
  cached = next;
  return next;
}

/** Current settings; re-renders when they change in this tab or another. The token itself is never exposed. */
export function useSettings(): SettingsSnapshot {
  return useSyncExternalStore(subscribe, snapshot, snapshot);
}
