import { accountLabel, confirmIdentity, deleteSignIn, signInKind } from "../auth.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, download } from "../api.js";
import { Dialog } from "../components/Dialog.jsx";
import { Icon } from "../components/Icons.jsx";
import { showToast } from "../toast.jsx";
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

      <BrowserButton />

      <ShareFromPhone />

      <TelegramBot />

      <div className="card settings-block">
        <h2 className="tight">{t("settings.account")}</h2>
        <p className="muted">{accountLabel(user)}</p>
        <button onClick={onSignOut}>{t("settings.signout")}</button>
      </div>

      <MyData />

      <DeleteAccount user={user} />
    </>
  );
}

/** The bookmarklet (idea №22): a bookmark that saves the open page to ReCall. No extension, no store listing.
 *  It opens /share?url=…&title=…, the same address the phone's Share menu uses (share.js), so the link is saved
 *  with an automatic topic, also after signing in. */
export function bookmarkletCode(origin = window.location.origin) {
  return `javascript:(()=>{window.open('${origin}/share?url='+encodeURIComponent(location.href)+'&title='+encodeURIComponent(document.title)+'&from=bm','_blank')})()`;
}

function BrowserButton() {
  const t = useT();
  const ref = useRef(null);
  const [copied, setCopied] = useState(false);
  const code = bookmarkletCode();
  // set outside React: React warns about javascript: links it renders itself
  useEffect(() => { ref.current?.setAttribute("href", code); }, [code]);
  async function copy() {
    try { await navigator.clipboard.writeText(code); setCopied(true); } catch { setCopied(false); }
  }
  return (
    <div className="card settings-block">
      <h2 className="tight">{t("settings.bm")}</h2>
      <p className="muted">{t("settings.bm.intro")}</p>
      <div className="bm-row">
        <a ref={ref} className="btn primary bookmarklet" onClick={(e) => { e.preventDefault(); showBmHint(t); }}
          draggable="true" title={t("settings.bm.drag")}>
          <Icon name="bookmark" size={16} />{t("settings.bm.name")}
        </a>
        <span className="muted small">{t("settings.bm.drag")}</span>
      </div>
      <details className="bm-more">
        <summary>{t("settings.bm.manual")}</summary>
        <ol className="muted small">
          <li>{t("settings.bm.m1")}</li>
          <li>{t("settings.bm.m2", { name: t("settings.bm.name") })}</li>
          <li>{t("settings.bm.m3")}</li>
        </ol>
        <div className="row">
          <input readOnly value={code} onFocus={(e) => e.target.select()} aria-label={t("settings.bm.code")} />
          <button onClick={copy}><Icon name="copy" size={16} />{copied ? t("share.copied") : t("share.copy")}</button>
        </div>
        <p className="muted small">{t("settings.bm.phone")}</p>
      </details>
    </div>
  );
}

// a click here (instead of a drag) would only open the bookmarklet on ReCall itself
const showBmHint = (t) => showToast({ text: t("settings.bm.clickHint"), ms: 6000 });

/** Download everything (idea №24): one ZIP with recall.json, bookmarks.html and the uploaded files. */
function MyData() {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run() {
    setBusy(true);
    setError("");
    try { await download("/me/export", "recall-export.zip"); } catch (err) { setError(err.message); } finally { setBusy(false); }
  }
  return (
    <div className="card settings-block">
      <h2 className="tight">{t("settings.export")}</h2>
      <p className="muted">{t("settings.export.intro")}</p>
      <button onClick={run} disabled={busy}><Icon name="download" size={16} />{busy ? t("settings.export.busy") : t("settings.export.button")}</button>
      {error && <p className="error">{error}</p>}
    </div>
  );
}

const DELETE_WORD = { uk: "ВИДАЛИТИ", en: "DELETE" };

/** Delete the account for good (idea №24). Typed word + a fresh sign-in; there is no undo. */
function DeleteAccount({ user }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [word, setWord] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const kind = signInKind();
  const need = DELETE_WORD[t.lang] || DELETE_WORD.uk;
  const ready = word.trim().toUpperCase() === need && (kind !== "password" || password);

  const close = () => { if (!busy) { setOpen(false); setWord(""); setPassword(""); setError(""); } };
  async function remove(e) {
    e.preventDefault();
    if (!ready) return;
    setBusy(true);
    setError("");
    try {
      await confirmIdentity(password); // before anything is deleted: a wrong password deletes nothing
      await api("/me/delete", { method: "POST", body: { confirm: "DELETE" } });
      sessionStorage.clear();
      await deleteSignIn(); // signs out; the app shows the landing page
      window.location.hash = "#/";
    } catch (err) {
      setError(err.code && t(err.code) !== err.code ? t(err.code) : err.message);
      setBusy(false);
    }
  }

  return (
    <div className="card settings-block danger-zone">
      <h2 className="tight">{t("settings.delete")}</h2>
      <p className="muted">{t("settings.delete.intro")}</p>
      <button className="danger" onClick={() => setOpen(true)}><Icon name="trash" size={16} />{t("settings.delete.button")}</button>
      {open && (
        <Dialog title={t("settings.delete.title")} onClose={close}>
          <form onSubmit={remove} className="delete-form">
            <p>{t("settings.delete.what", { account: accountLabel(user) })}</p>
            <ul className="muted small">
              <li>{t("settings.delete.l1")}</li>
              <li>{t("settings.delete.l2")}</li>
              <li>{t("settings.delete.l3")}</li>
            </ul>
            <p className="warn-box small">{t("settings.delete.export")}</p>
            <label className="field">{t("settings.delete.type", { word: need })}
              <input autoFocus value={word} onChange={(e) => setWord(e.target.value)} autoComplete="off" spellCheck={false} />
            </label>
            {kind === "password" && (
              <label className="field">{t("settings.delete.password")}
                <input type="password" value={password} autoComplete="current-password" onChange={(e) => setPassword(e.target.value)} />
              </label>
            )}
            {kind === "google" && <p className="muted small">{t("settings.delete.google")}</p>}
            {error && <p className="error">{error}</p>}
            <div className="dialog-actions">
              <button type="button" onClick={close} disabled={busy}>{t("common.cancel")}</button>
              <button className="danger" disabled={!ready || busy}>{busy ? t("common.wait") : t("settings.delete.confirm")}</button>
            </div>
          </form>
        </Dialog>
      )}
    </div>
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
  const unlink = () => run(async () => { await api("/telegram", { method: "DELETE" }); await load(); });

  if (!state?.enabled) return null;
  return (
    <div className="card settings-block telegram-block">
      <h2 className="tight">{t("settings.tg")}</h2>
      {state.linked ? (
        <>
          <p className="ok">{t("settings.tg.linked", { bot: state.bot || "bot" })}</p>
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