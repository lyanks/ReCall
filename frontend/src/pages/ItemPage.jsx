import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { EditItemDialog } from "../components/EditItemDialog.jsx";
import { Icon, SourceIcon } from "../components/Icons.jsx";
import { Note, StudyButtons } from "../components/ItemList.jsx";
import { TopicDialog } from "../components/TopicDialog.jsx";
import { useT } from "../i18n.jsx";
import { deleteWithUndo } from "../itemActions.js";
import { go } from "../router.js";
import { showToast, useOnChanged } from "../toast.jsx";

const TEXT_PREVIEW = 1200; // characters of the extracted text shown before "Show all"

/** Everything about one material in one place: summary, extracted text, tags, note, prep mark and actions. */
export function ItemPage({ id }) {
  const t = useT();
  const [item, setItem] = useState(null);
  const [error, setError] = useState("");
  const [notFound, setNotFound] = useState(false);
  const [dialog, setDialog] = useState(""); // "" | "edit" | "topic"
  const [noting, setNoting] = useState(false);
  const [fullText, setFullText] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setItem(await api(`/items/${id}`));
      setError("");
    } catch (err) {
      if (/not found/i.test(err.message)) setNotFound(true);
      else setError(err.message);
    }
  }, [id]);
  useEffect(() => { load(); }, [load]);
  useOnChanged(load);
  // while the source is still being read, look again every 2 s
  useEffect(() => {
    if (item?.status !== "processing") return;
    const timer = setTimeout(load, 2000);
    return () => clearTimeout(timer);
  }, [item, load]);

  async function patch(body) {
    setError("");
    const next = await api(`/items/${id}`, { method: "PATCH", body });
    setItem((old) => ({ ...old, ...next }));
    return next;
  }
  const run = (fn) => async (...args) => {
    setBusy(true);
    try { await fn(...args); } catch (err) { setError(err.message); } finally { setBusy(false); }
  };

  if (notFound) {
    return (
      <div className="card empty-state">
        <p>{t("itemPage.gone")}</p>
        <button onClick={() => go("/library")}>{t("library.back")}</button>
      </div>
    );
  }
  if (!item) return error ? <p className="error">{error}</p> : null;

  const keyTopics = (t.lang === "en" && item.key_topics_en?.length ? item.key_topics_en : item.key_topics) || [];
  const summary = t.lang === "en" ? item.summary_en || item.summary : item.summary || item.summary_en;
  const text = item.text || "";
  const longText = text.length > TEXT_PREVIEW;
  const topicPath = `/library/${encodeURIComponent(item.topic)}`;

  async function remove() {
    go(topicPath); // leave first: this page has nothing to show once the material is gone
    try { await deleteWithUndo(item, t); } catch (err) { showToast({ text: err.message, error: true }); }
  }

  return (
    <article className="item-page">
      <div className="results-head">
        <a className="back" href={`#${topicPath}`}><Icon name="back" size={16} />{t.topic(item.topic)}</a>
      </div>

      <header className="card item-hero">
        {item.image_url
          ? <img className="item-hero-img" src={item.image_url} alt="" referrerPolicy="no-referrer"
              onError={(e) => { e.currentTarget.style.display = "none"; }} />
          : <SourceIcon type={item.source_type} size={28} />}
        <div className="item-hero-body">
          <h1 className="item-page-title">{item.title || item.url}</h1>
          <div className="meta">
            <button className="chip chip-btn" onClick={() => setDialog("topic")} title={t("item.changeTopic")}>
              {t.topic(item.topic)}
            </button>
            <span>{t.source(item.source_type)} · {t("itemPage.added", { date: t.date(item.created_at, { day: "numeric", month: "long", year: "numeric" }) })}</span>
            {item.status === "processing" && <span className="status processing">{t("item.processing")}</span>}
            {item.status === "failed" && <span className="error status">{t("item.failed")}</span>}
          </div>
          <div className="item-page-actions">
            <a className="btn primary" href={item.url} target="_blank" rel="noreferrer">
              <Icon name="external" size={18} />{t("itemPage.open")}
            </a>
            {item.status === "failed" && (
              <button disabled={busy} onClick={run(async () => { setItem(await api(`/items/${id}/refresh`, { method: "POST" })); })}>
                <Icon name="repeat" size={16} />{t("item.retry")}
              </button>
            )}
            <button onClick={() => setDialog("edit")}><Icon name="pencil" size={16} />{t("edit.title")}</button>
            <button onClick={() => setDialog("topic")}><Icon name="tag" size={16} />{t("item.changeTopic")}</button>
            <button className="ghost icon-danger" onClick={remove}><Icon name="trash" size={16} />{t("item.delete")}</button>
          </div>
        </div>
      </header>

      {error && <p className="error">{error}</p>}

      <section className="card item-section">
        <h2>{t("prep.mode")}</h2>
        <StudyButtons item={item} onStudy={run((_, study) => patch({ study }))} />
      </section>

      <section className="card item-section">
        <div className="item-section-head">
          <h2>{t("note.title")}</h2>
          {!item.note && !noting && <button className="ghost" onClick={() => setNoting(true)}><Icon name="note" size={16} />{t("note.add")}</button>}
        </div>
        <Note item={item} editing={noting} onEditing={setNoting} onSave={(note) => patch({ note })} />
        {!item.note && !noting && <p className="muted small">{t("note.hint")}</p>}
      </section>

      {(summary || keyTopics.length > 0) && (
        <section className="card item-section">
          <h2><Icon name="sparkle" size={18} />{t("itemPage.summary")}</h2>
          {summary && <p className="item-summary">{summary}</p>}
          {keyTopics.length > 0 && <div className="tags">{keyTopics.map((k) => <span key={k} className="tag">{k}</span>)}</div>}
        </section>
      )}

      <section className="card item-section">
        <div className="item-section-head">
          <h2><Icon name="hash" size={18} />{t("tags.title")}</h2>
          <button className="ghost" onClick={() => setDialog("edit")}><Icon name="pencil" size={16} />{t("edit.title")}</button>
        </div>
        {item.tags?.length
          ? <div className="tags">{item.tags.map((k) => <span key={k} className="tag user-tag">#{k}</span>)}</div>
          : <p className="muted small">{item.needs_tags ? t("tags.promptText") : t("itemPage.noTags")}</p>}
      </section>

      <section className="card item-section">
        <h2>{t("itemPage.text")}</h2>
        {text ? (
          <>
            <div className={`item-text${longText && !fullText ? " clipped" : ""}`}>
              {longText && !fullText ? `${text.slice(0, TEXT_PREVIEW)}…` : text}
            </div>
            {longText && (
              <button className="ghost" onClick={() => setFullText(!fullText)}>
                {fullText ? t("itemPage.less") : t("itemPage.more", { n: text.length.toLocaleString(t.lang === "en" ? "en-GB" : "uk-UA") })}
              </button>
            )}
            {fullText && item.text_truncated && <p className="muted small">{t("itemPage.truncated")}</p>}
          </>
        ) : (
          <p className="muted small">{item.status === "processing" ? t("item.processing") : t("itemPage.noText")}</p>
        )}
      </section>

      {dialog === "edit" && (
        <EditItemDialog item={item} onCancel={() => setDialog("")}
          onSave={async (body) => { await patch(body); setDialog(""); }} />
      )}
      {dialog === "topic" && (
        <TopicDialog current={item.topic} onCancel={() => setDialog("")}
          onConfirm={run(async (topic) => { await patch({ topic }); setDialog(""); })} />
      )}
    </article>
  );
}
