import { Monitor, Moon, Sun } from "lucide-react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useHealth } from "../api/queries";
import { DEMO, setTheme, useSettings, type Theme } from "../config";

const NAV = [
  { to: "/", label: "Overview", end: true },
  { to: "/runs", label: "Runs", end: false },
  { to: "/evals", label: "Evals", end: false },
  { to: "/cases", label: "Cases", end: false },
  { to: "/settings", label: "Settings", end: false },
];

const NEXT_THEME: Record<Theme, Theme> = { system: "light", light: "dark", dark: "system" };
const THEME_WORDS: Record<Theme, string> = { system: "Theme follows your system", light: "Light theme", dark: "Dark theme" };
const THEME_ICON = { system: Monitor, light: Sun, dark: Moon };

/** The left rail: the wordmark, the pages, the primary action and the theme. On a phone it becomes a top bar. */
export function Layout() {
  const { theme } = useSettings();
  const health = useHealth();
  const location = useLocation();
  const running = DEMO ? 0 : (health.data?.queue.running ?? 0);
  const ThemeIcon = THEME_ICON[theme];
  const onRunsPage = location.pathname.startsWith("/runs") && location.pathname !== "/runs/new";

  return (
    <div className="shell">
      <a className="skip-link" href="#main">Skip to content</a>
      <aside className="rail">
        <NavLink to="/" className="wordmark" aria-label="autopilot, overview">autopilot</NavLink>
        <nav aria-label="Main" className="rail-nav">
          {NAV.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end}
              className={({ isActive }) => (isActive || (item.to === "/runs" && onRunsPage) ? "rail-link is-active" : "rail-link")}>
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="rail-foot">
          {running ? (
            <p className="rail-status" role="status">
              <span className="rail-dots" aria-hidden="true"><i /><i /><i /></span>
              {running === 1 ? "A run is in progress" : `${running} runs are in progress`}
            </p>
          ) : null}
          {DEMO ? null : <NavLink to="/runs/new" className="btn primary">Start a run</NavLink>}
          <button type="button" className="rail-theme" onClick={() => setTheme(NEXT_THEME[theme])}
            aria-label={`${THEME_WORDS[theme]}. Change theme`}>
            <ThemeIcon aria-hidden="true" className="icon" />
            {THEME_WORDS[theme]}
          </button>
        </div>
      </aside>
      <div className="main-col">
        {DEMO ? (
          <p className="demo-banner">
            A read-only demo with real runs and evals exported from a local install. Starting runs and opening pull requests need the local app.
          </p>
        ) : null}
        <main id="main" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
