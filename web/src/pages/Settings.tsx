import { useState, type FormEvent } from "react";
import { DEFAULT_API_URL, DEMO, clearToken, getApiUrl, saveConnection, setBackground, setTheme, useSettings, type Theme } from "../config";

const THEMES: { value: Theme; label: string }[] = [
  { value: "system", label: "Follow the system" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
];

function Connection() {
  const { hasToken } = useSettings();
  const [apiUrl, setApiUrl] = useState(() => getApiUrl());
  const [token, setToken] = useState("");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const urlValid = /^https?:\/\/[^\s/]+(:\d+)?$/.test(apiUrl.trim().replace(/\/+$/, ""));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!urlValid) return;
    // An empty field keeps the saved token.
    const ok = saveConnection(apiUrl, token.trim() ? token : null);
    setToken("");
    setMessage(ok ? { ok: true, text: "Saved." } : { ok: false, text: "This browser blocked storage, so the settings last only until you reload." });
  };

  return (
    <section className="panel" aria-labelledby="conn-heading">
      <h2 id="conn-heading">API connection</h2>
      <form className="form" onSubmit={submit} noValidate>
        <div className="field">
          <label htmlFor="api-url">API address</label>
          <input id="api-url" type="url" spellCheck={false} value={apiUrl} onChange={(e) => setApiUrl(e.target.value)}
            aria-invalid={!urlValid} aria-describedby="api-url-help" />
          <p className="help" id="api-url-help">Where <code>python -m autopilot.cli serve</code> listens. Default {DEFAULT_API_URL}.</p>
          {!urlValid ? <p className="form-error">Use an address like {DEFAULT_API_URL}.</p> : null}
        </div>
        <div className="field">
          <label htmlFor="token">API token</label>
          <input id="token" type="password" autoComplete="off" spellCheck={false} value={token}
            placeholder={hasToken ? "Saved. Type a new one to replace it" : "AUTOPILOT_API_TOKEN from your .env"}
            onChange={(e) => setToken(e.target.value)} aria-describedby="token-help" />
          <p className="help" id="token-help">
            Needed to start runs, cancel them and open pull requests. It stays in this browser&apos;s local storage and is sent only to the API address above.
          </p>
        </div>
        <div className="actions">
          <button type="submit" className="btn primary" disabled={!urlValid}>Save connection</button>
          {hasToken ? <button type="button" className="btn" onClick={() => { clearToken(); setMessage({ ok: true, text: "Token removed." }); }}>Remove token</button> : null}
        </div>
        {message ? <p className={message.ok ? "muted" : "form-error"} role="status">{message.text}</p> : null}
      </form>
    </section>
  );
}

export function Settings() {
  const { theme, background } = useSettings();
  return (
    <div className="page narrow">
      <h1 className="page-title">Settings</h1>
      {DEMO ? <p className="muted measure">The demo reads saved files only, so there is no API connection to set up.</p> : <Connection />}
      <section className="panel" aria-labelledby="theme-heading">
        <h2 id="theme-heading">Theme</h2>
        <fieldset className="segmented">
          <legend className="visually-hidden">Theme</legend>
          {THEMES.map((t) => (
            <label key={t.value} className={theme === t.value ? "is-checked" : undefined}>
              <input type="radio" name="theme" value={t.value} checked={theme === t.value} onChange={() => setTheme(t.value)} />
              {t.label}
            </label>
          ))}
        </fieldset>
      </section>
      <section className="panel" aria-labelledby="background-heading">
        <h2 id="background-heading">Animated background</h2>
        <label className="switch">
          <input type="checkbox" role="switch" checked={background} onChange={(e) => setBackground(e.target.checked)} />
          <span className="switch-track" aria-hidden="true"><span className="switch-thumb" /></span>
          <span>Show the test grid on the overview</span>
        </label>
        <p className="help">
          The grid turns from red to green once when the overview opens. It stops by itself, pauses while the tab is hidden, and
          stays still if your system asks for reduced motion.
        </p>
      </section>
    </div>
  );
}

export function NotFound() {
  return (
    <div className="page narrow">
      <h1 className="page-title">Nothing here</h1>
      <p className="muted">This address doesn&apos;t match a page. Use the menu above to find runs, evals and cases.</p>
    </div>
  );
}
