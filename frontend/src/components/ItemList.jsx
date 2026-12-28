import { useEffect, useState } from "react";
import { api } from "../api.js";
import { useT } from "../i18n.jsx";
import { Icon, SourceIcon } from "./Icons.jsx";
import { EditItemDialog } from "./EditItemDialog.jsx";
import { TopicDialog } from "./TopicDialog.jsx";
import { NOTE_MAX } from "../validate.js";
import { deleteWithUndo, itemHref } from "../itemActions.js";

/** Preview picture (YouTube thumbnail, page og:image); the source icon when there is none or it fails to load. */
function Thumb({ item }) {
  const [broken, setBroken] = useState(false);
  if (!item.image_url || broken) return <SourceIcon type={item.source_type} />;
  return (
    <a className="thumb" href={itemHref(item)} tabIndex={-1} aria-hidden="true">
      <img src={item.image_url} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setBroken(true)} />
      <SourceIcon type={item.source_type} size={12} />
    </a>
  );
}

/** The user's own note on the card: shown as text, edited in place (Ctrl+Enter saves, Esc cancels). */
export function Note({ item, editing, onEditing, onSave }) {
  const t = useT();
  const [draft, setDraft] = useState(item.note || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { if (editing) { setDraft(item.note || ""); setError(""); } }, [editing, item.note]);

  async function save(e) {
    e?.preventDefault();
    setBusy(true);
    setError("");
    try { await onSave(draft); onEditing(false); } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  if (editing) {
    return (
      <form className="note-form" onSubmit={save}>
        <textarea autoFocus value={draft} maxLength={NOTE_MAX} rows={3} aria-label={t("note.title")}
          placeholder={t("note.placeholder")} onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) save(e);
            if (e.key === "Escape") { e.stopPropagation(); onEditing(false); }
          }} />
        {error && <p className="error small">{error}</p>}
        <div className="note-actions">
          <span className="muted small">{t("note.hint")}</span>
          <button type="button" className="ghost" onClick={() => onEditing(false)}>{t("common.cancel")}</button>
          <button className="primary" disabled={busy}>{busy ? t("common.wait") : t("common.save")}</button>
        </div>
      </form>
    );
  }
  if (!item.note) return null;
  return (
    <button type="button" className="note" onClick={() => onEditing(true)} title={t("note.edit")}>
      <Icon name="note" size={15} /><span>{item.note}</span>
    </button>
  );
}

/** Exam prep marks on a card: "learned" and "review"; pressing the active one clears it. */
export function StudyButtons({ item, onStudy }) {
  const t = useT();
  const mark = (value, icon, label) => {
    const on = item.study === value;
    return (
      <button type="button" className={`study-btn study-${value}${on ? " active" : ""}`} aria-pressed={on}
        title={on ? t("prep.undo") : label} onClick={() => onStudy(item, on ? "new" : value)}>
        <Icon name={icon} size={16} />{label}
      </button>
    );
  };
  return (
    <div className="study-row">
      {mark("learned", "check", t("prep.learned"))}
      {mark("review", "repeat", t("prep.review"))}
    </div>
  );
}

function ItemCard({ item, showTopic, prep, onEdit, onTags, onDelete, onRetry, onNote, onStudy }) {
  const t = useT();
  const [noting, setNoting] = useState(false);
  // AI key topics: English ones in the English interface when we have them
  const keyTopics = (t.lang === "en" && item.key_topics_en?.length ? item.key_topics_en : item.key_topics) || [];
  // AI summary in the interface language; fall back to the other language if only one exists
  const summary = t.lang === "en" ? item.summary_en || item.summary : item.summary || item.summary_en;
  return (
    <article className={`card item${prep ? ` prep study-${item.study || "new"}` : ""}`}>
      <Thumb item={item} />
      <div className="item-body">
        {/* the title opens the material's own page; the source opens from the "↗" link below */}
        <a className="item-title" href={itemHref(item)}>{item.title || item.url}</a>
        <div className="meta">
          {showTopic && <span className="chip">{t.topic(item.topic)}</span>}
          <span>{t.source(item.source_type)}{item.created_at && ` · ${t.ago(item.created_at)}`}</span>
          <a className="src-link" href={item.url} target="_blank" rel="noreferrer" title={item.url}>
            <Icon name="external" size={13} />{t("item.open")}
          </a>
          {!prep && item.study && item.study !== "new" && (
            <span className={`study-chip study-${item.study}`}>{t(`prep.${item.study}`)}</span>
          )}
          {item.status === "processing" && <span className="status processing">{t("item.processing")}</span>}
          {item.status === "failed" && !item.tags?.length && <span className="error status">{t("item.failed")}</span>}
          {item.status === "failed" && (
            <button className="retry" onClick={() => onRetry(item)}>{t("item.retry")}</button>
          )}
        </div>
        {summary
          ? <p className="snippet summary" title={t("item.aiSummary")}>{summary}</p>
          : item.snippet && <p className="snippet">{item.snippet}</p>}
        {(item.tags?.length > 0 || item.needs_tags) && (
          <div className="tags">
            {item.tags?.map((k) => <span key={k} className="tag user-tag">#{k}</span>)}
            {item.needs_tags && (
              <button className="needs-tags" onClick={() => onTags(item, true)}>
                <Icon name="hash" size={14} />{t("tags.add")}
              </button>
            )}
          </div>
        )}
        {keyTopics.length > 0 && (
          <div className="tags">{keyTopics.map((k) => <span key={k} className="tag">{k}</span>)}</div>
        )}
        <Note item={item} editing={noting} onEditing={setNoting} onSave={(note) => onNote(item, note)} />
        {prep && <StudyButtons item={item} onStudy={onStudy} />}
      </div>
      <div className="actions">
        {!item.note && !noting && (
          <button className="ghost icon" onClick={() => setNoting(true)} title={t("note.add")} aria-label={t("note.add")}>
            <Icon name="note" size={18} />
          </button>
        )}
        <button className="ghost icon" onClick={() => onTags(item, false)} title={t("edit.title")} aria-label={t("edit.title")}>
          <Icon name="pencil" size={18} />
        </button>
        <button className="ghost icon" onClick={() => onEdit(item)} title={t("item.changeTopic")} aria-label={t("item.changeTopic")}>
          <Icon name="tag" size={18} />
        </button>
        <button className="ghost icon icon-danger" onClick={() => onDelete(item)} title={t("item.delete")} aria-label={t("item.delete")}>
          <Icon name="trash" size={18} />
        </button>
      </div>
    </article>
  );
}

/** Items with rename-topic and delete (with confirmation). groupByTopic = library view.
 *  prep = exam prep mode: each card gets "learned" / "review" buttons; onStudy(item, mark) changes the mark. */
export function ItemList({ items, groupByTopic, prep, onStudy, onChanged, askTagsFor, onAsked }) {
  const t = useT();
  const [editing, setEditing] = useState(null);
  const [tagging, setTagging] = useState(null); // { item, prompt }

  // Home asks us to open the tags popup for a just-added TikTok/Instagram we could not read
  useEffect(() => {
    if (askTagsFor) { setTagging({ item: askTagsFor, prompt: true }); onAsked?.(); }
  }, [askTagsFor, onAsked]);

  async function saveEdit(body) {
    await api(`/items/${tagging.item.id}`, { method: "PATCH", body });
    setTagging(null);
    onChanged();
  }

  async function saveTopic(topic) {
    await api(`/items/${editing.id}`, { method: "PATCH", body: { topic } });
    setEditing(null);
    onChanged();
  }

  async function saveNote(item, note) {
    await api(`/items/${item.id}`, { method: "PATCH", body: { note } });
    onChanged();
  }

  async function retry(item) {
    await api(`/items/${item.id}/refresh`, { method: "POST" });
    onChanged();
  }

  // no "are you sure?": the material goes at once and the toast offers "Undo"
  const [deleteError, setDeleteError] = useState("");
  async function remove(item) {
    setDeleteError("");
    try { await deleteWithUndo(item, t); } catch (err) { setDeleteError(err.message); }
  }

  const card = (i) => (
    <ItemCard key={i.id} item={i} showTopic={!groupByTopic && !prep} prep={prep} onStudy={onStudy} onNote={saveNote}
      onEdit={setEditing} onDelete={remove} onRetry={retry}
      onTags={(item, prompt) => setTagging({ item, prompt })} />
  );

  let body;
  if (prep) {
    // the review plan: what to go over again first, then what is new, then what is done
    body = ["review", "new", "learned"].map((g) => {
      // oldest first inside a group: lectures are usually saved in the order they were given
      const list = items.filter((i) => (i.study || "new") === g)
        .sort((a, b) => new Date(a.created_at) - new Date(b.created_at) || a.id - b.id);
      return list.length > 0 && (
        <section key={g} className={`prep-group prep-${g}`}>
          <h2>{t(`prep.group.${g}`)} <span className="muted">({list.length})</span></h2>
          <div className="item-list">{list.map(card)}</div>
        </section>
      );
    });
  } else if (groupByTopic) {
    const groups = items.reduce((acc, i) => ((acc[i.topic] ||= []).push(i), acc), {});
    body = Object.entries(groups).sort(([a], [b]) => a.localeCompare(b)).map(([topic, list]) => (
      <section key={topic}>
        <h2>{t.topic(topic)} <span className="muted">({list.length})</span></h2>
        <div className="item-list">{list.map(card)}</div>
      </section>
    ));
  } else {
    body = <div className="item-list">{items.map(card)}</div>;
  }

  return (
    <>
      {deleteError && <p className="error">{deleteError}</p>}
      {body}
      {editing && (
        <TopicDialog current={editing.topic} onConfirm={saveTopic} onCancel={() => setEditing(null)} />
      )}
      {tagging && (
        <EditItemDialog item={tagging.item} prompt={tagging.prompt} onSave={saveEdit} onCancel={() => setTagging(null)} />
      )}
    </>
  );
}
