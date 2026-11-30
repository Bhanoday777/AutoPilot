import { Monitor, Moon, Sun } from "lucide-react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { DEMO, setTheme, useSettings, type Theme } from "../config";

const NAV = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/runs", label: "Runs", end: false },
  { to: "/evals", label: "Evals", end: false },
  { to: "/cases", label: "Cases", end: false },
  { to: "/settings", label: "Settings", end: false },
];

const NEXT_THEME: Record<Theme, Theme> = { system: "light", light: "dark", dark: "system" };
const THEME_LABEL: Record<Theme, string> = { system: "Theme: follows the system", light: "Theme: light", dark: "Theme: dark" };
const THEME_ICON = { system: Monitor, light: Sun, dark: Moon };

export function Layout() {
  const { theme } = useSettings();
  const location = useLocation();
  const ThemeIcon = THEME_ICON[theme];
  const onRunsPage = location.pathname.startsWith("/runs") && location.pathname !== "/runs/new";

  return (
    <div className="shell">
      <a className="skip-link" href="#main">Skip to content</a>
      <header className="bar">
        <NavLink to="/" className="brand" aria-label="Autopilot, dashboard">
          <svg className="brand-mark" viewBox="0 0 20 20" aria-hidden="true">
            <circle cx="10" cy="10" r="7" fill="none" stroke="currentColor" strokeWidth="2" />
            <path d="M10 3v14" stroke="var(--accent)" strokeWidth="2.5" />
          </svg>
          Autopilot
        </NavLink>
        <nav aria-label="Main" className="nav">
          {NAV.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end}
              className={({ isActive }) => (isActive || (item.to === "/runs" && onRunsPage) ? "nav-link is-active" : "nav-link")}>
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="bar-end">
          {DEMO ? null : <NavLink to="/runs/new" className="btn primary btn-small">New run</NavLink>}
          <button type="button" className="icon-btn" onClick={() => setTheme(NEXT_THEME[theme])}
            aria-label={`${THEME_LABEL[theme]}. Change theme`} title={THEME_LABEL[theme]}>
            <ThemeIcon aria-hidden="true" className="icon" />
          </button>
        </div>
      </header>
      {DEMO ? (
        <p className="demo-banner">
          Read-only demo with real runs and evals exported from a local install. Starting runs and opening pull requests need the local app.
        </p>
      ) : null}
      <main id="main" tabIndex={-1}>
        <Outlet />
      </main>
    </div>
  );
}
