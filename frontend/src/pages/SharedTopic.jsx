// A topic someone shared through a view-only link (#/s/<token>, idea №23). Opens without an account.
// Shows titles, sources, summaries and key phrases; the owner's personal notes never reach this page.
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { Icon, SourceIcon } from "../components/Icons.jsx";
import { LanguageSwitch, useT } from "../i18n.jsx";

const FILE_PREFIX = "/api/files/"; // an uploaded file: "save to my library" would only copy a link to it

function SharedCard({ item, canSave, topic }) {
  const t = useT();
  const [state, setState] = useState(""); // "" | "saving" | "saved" | "dup" | error text
  const summary = t.lang === "en" ? item.summary_en || item.summary : item.summary || item.summary_en;
  const keyTopics = (t.lang === "en" && item.key_topics_en?.length ? item.key_topics_en : item.key_topics) || [];
  const upload = item.url.startsWith(FILE_PREFIX);

  async function save() {
    setState("saving");
    try {
      await api("/items", { method: "POST", body: { url: item.url, topic } });
      setState("saved");
    } catch (err) {
      setState(err.code === "duplicate" ? "dup" : err.message);
    }
  }

  return (
    <article className="card item shared-item">
      {item.image_url
        ? <img className="thumb shared-thumb" src={item.image_url} alt="" loading="lazy" referrerPolicy="no-referrer" />
        : <SourceIcon type={item.source_type} />}
      <div className="item-body">
        <a className="item-title" href={item.url} target="_blank" rel="noreferrer">{item.title}</a>
        <div className="meta">
          <span>{t.source(item.source_type)} · {t.ago(item.created_at)}</span>
          <a className="src-link" href={item.url} target="_blank" rel="noreferrer"><Icon name="external" size={13} />{t("item.open")}</a>
        </div>
        {summary && <p className="snippet summary">{summary}</p>}
        {(item.tags.length > 0 || keyTopics.length > 0) && (
          <div className="tags">
            {item.tags.map((k) => <span key={`u${k}`} className="tag user-tag">#{k}</span>)}
            {keyTopics.map((k) => <span key={k} className="tag">{k}</span>)}
          </div>
        )}
      </div>
      {canSave && !upload && (
        <div className="actions">
          {state === "saved" || state === "dup"
            ? <span className="ok small">{t(state === "saved" ? "shared.saved" : "shared.dup")}</span>
            : <button className="ghost" disabled={state === "saving"} onClick={save} title={t("shared.saveHint")}>
                <Icon name="plus" size={16} />{t("shared.save")}
              </button>}
          {state && !["saving", "saved", "dup"].includes(state) && <span className="error small">{state}</span>}
        </div>
      )}
    </article>
  );
}

export function SharedTopic({ token, user }) {
  const t = useT();
  const [data, setData] = useState(undefined); // undefined = loading, null = link off or wrong
  useEffect(() => { api(`/shared/${encodeURIComponent(token)}`).then(setData).catch(() => setData(null)); }, [token]);
  useEffect(() => { if (data) document.title = `${t.topic(data.topic)} · ReCall`; }, [data, t]);

  return (
    <div className="shared-page">
      <header className="land-bar">
        <a className="brand small-brand" href="#/"><img className="brand-logo" src="/logo.svg" alt="" width="26" height="26" /><span><span className="mark">Re</span>Call</span></a>
        <LanguageSwitch compact />
        {user
          ? <a className="btn" href="#/library">{t("shared.myLibrary")}</a>
          : <a className="btn primary" href="#/signup">{t("shared.try")}</a>}
      </header>
      <main className="page">
        {data === undefined && <p className="muted">{t("common.wait")}</p>}
        {data === null && (
          <div className="card empty shared-off">
            <h1 className="page-title">{t("shared.offTitle")}</h1>
            <p className="muted">{t("shared.offText")}</p>
          </div>
        )}
        {data && (
          <>
            <p className="kicker">{t("shared.kicker")}</p>
            <h1 className="page-title">{t.topic(data.topic)} <span className="muted">({data.items.length})</span></h1>
            <p className="page-sub">{data.owner ? t("shared.by", { name: data.owner }) : t("shared.byAnon")}</p>
            {data.items.length === 0 && <p className="muted empty">{t("shared.empty")}</p>}
            <div className="item-list">
              {data.items.map((i, n) => <SharedCard key={`${n}-${i.url}`} item={i} canSave={!!user} topic={data.topic} />)}
            </div>
            {!user && (
              <div className="card shared-cta">
                <p>{t("shared.ctaText")}</p>
                <a className="btn primary" href="#/signup">{t("shared.try")}</a>
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}
