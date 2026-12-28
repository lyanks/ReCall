import { accountLabel } from "../auth.js";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { LanguageSwitch, useT } from "../i18n.jsx";
import { loadPrefs, savePrefs } from "../prefs.js";
import { isInstalled, isIOS, useInstall } from "../share.js";

export function Settings({ user, onUserChanged, onSignOut }) {
  const t = useT();
  const [name, setName] = useState(user.name);
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");
  const [prefs, setPrefs] = useState(loadPrefs);

  function setPref(key, value) {
    const next = { ...loadPrefs(), [key]: value };
    setPrefs(next);
    savePrefs(next);
  }

  async function saveName(e) {
    e.preventDefault();
    setError("");
    setSaved("");
    try {
      onUserChanged(await api("/me", { method: "PATCH", body: { name } }));
      setSaved("ok");
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <>
      <h1 className="page-title">{t("settings.title")}</h1>

      <form className="card settings-block" onSubmit={saveName}>
        <h2 className="tight">{t("settings.name")}</h2>
        <div className="row">
          <input value={name} maxLength={120} required onChange={(e) => { setName(e.target.value); setSaved(""); }} />
          <button className="primary" disabled={!name.trim() || name.trim() === user.name}>{t("common.save")}</button>
        </div>
        {saved && <p className="ok">{t("common.saved")}</p>}
        {error && <p className="error">{error}</p>}
      </form>

      <div className="card settings-block">
        <h2 className="tight">{t("settings.language")}</h2>
        <LanguageSwitch />
      </div>

      <div className="card settings-block">
        <h2 className="tight">{t("settings.theme")}</h2>
        <div className="segmented" role="radiogroup">
          {["system", "light", "dark"].map((v) => (
            <button key={v} role="radio" aria-checked={prefs.theme === v}
              className={prefs.theme === v ? "active" : ""} onClick={() => setPref("theme", v)}>{t(`settings.theme.${v}`)}</button>
          ))}
        </div>
      </div>

      <div className="card settings-block">
        <h2 className="tight">{t("settings.home")}</h2>
        <label className="field">{t("settings.recentCount")}
          <select value={prefs.recentCount} onChange={(e) => setPref("recentCount", Number(e.target.value))}>
            {[3, 5, 10, 20].map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
      </div>

      <ShareFromPhone />

      <TelegramBot />

      <div className="card settings-block">
        <h2 className="tight">{t("settings.account")}</h2>
        <p className="muted">{accountLabel(user)}</p>
        <button onClick={onSignOut}>{t("settings.signout")}</button>
      </div>
    </>
  );
}

/** How to save links from other apps: install ReCall, then pick it in the phone's Share menu (Android). */
function ShareFromPhone() {
  const t = useT();
  const { canInstall, install } = useInstall();
  const installed = isInstalled();
  return (
    <div className="card settings-block">
      <h2 className="tight">{t("settings.share")}</h2>
      {isIOS() ? (
        <p className="muted">{t("settings.share.ios")}</p>
      ) : (
        <>
          <p className="muted">{t(installed ? "settings.share.installed" : "settings.share.android")}</p>
          {!installed && canInstall && <button className="primary" onClick={install}>{t("settings.share.install")}</button>}
        </>
      )}
    </div>
  );
}

/** Link a Telegram chat with a one-time code; then links forwarded to the bot are saved (idea №20).
 *  Hidden while the server has no bot token. */
function TelegramBot() {
  const t = useT();
  const [state, setState] = useState(null); // GET /telegram
  const [code, setCode] = useState(null); // { code, link, expires_in, until }
  const [error, setError] = useState("");
  const load = useCallback(() => api("/telegram").then(setState).catch(() => setState(null)), []);
  useEffect(() => { load(); }, [load]);

  // while a code is shown, check every few seconds whether the chat has been linked
  const waiting = code && !state?.linked;
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => {
      if (Date.now() > code.until) { setCode(null); return; }
      load();
    }, 3000);
    return () => clearInterval(timer);
  }, [waiting, code, load]);
  useEffect(() => { if (state?.linked) setCode(null); }, [state?.linked]);

  async function run(fn) {
    setError("");
    try { await fn(); } catch (err) { setError(err.message); }
  }
  const connect = () => run(async () => {
    const c = await api("/telegram/code", { method: "POST" });
    setCode({ ...c, until: Date.now() + c.expires_in * 1000 });
  });
  const setReminders = (on) => run(async () => setState(await api("/telegram", { method: "PATCH", body: { reminders: on } })));
  const unlink = () => run(async () => { await api("/telegram", { method: "DELETE" }); await load(); });

  if (!state?.enabled) return null;
  return (
    <div className="card settings-block telegram-block">
      <h2 className="tight">{t("settings.tg")}</h2>
      {state.linked ? (
        <>
          <p className="ok">{t("settings.tg.linked", { bot: state.bot || "bot" })}</p>
          <label className="check-row">
            <input type="checkbox" checked={state.reminders} onChange={(e) => setReminders(e.target.checked)} />
            {t("settings.tg.reminders")}
          </label>
          <button onClick={unlink}>{t("settings.tg.unlink")}</button>
        </>
      ) : (
        <>
          <p className="muted">{t("settings.tg.intro")}</p>
          {!code && <button className="primary" onClick={connect}>{t("settings.tg.connect")}</button>}
          {code && (
            <>
              {code.link && <a className="btn primary" href={code.link} target="_blank" rel="noreferrer">{t("settings.tg.open")}</a>}
              <p className="muted small">{code.link ? t("settings.tg.code", { bot: state.bot }) : t("settings.tg.codeOnly")}</p>
              <p className="tg-code"><code>{code.code}</code></p>
              <p className="muted small" role="status">{t("settings.tg.waiting")}</p>
            </>
          )}
        </>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  );
}

/** Login accounts: add an email, confirm it by link, then it is used for "Forgot password?". */