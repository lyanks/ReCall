// Sort out "Unsorted" one material at a time (idea №15): each card offers the 2-3 topics it most likely belongs to.
// One press files it and brings up the next, like sorting an inbox into folders. Keys 1-3 pick, S skips.
import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { Icon, SourceIcon } from "../components/Icons.jsx";
import { TopicDialog } from "../components/TopicDialog.jsx";
import { useT } from "../i18n.jsx";
import { itemHref } from "../itemActions.js";
import { go } from "../router.js";
import { notifyChanged, showToast } from "../toast.jsx";

export function SortUnsorted() {
  const t = useT();
  const [queue, setQueue] = useState(null); // { total, cards }
  const [pos, setPos] = useState(0);
  const [done, setDone] = useState(0);
  const [picking, setPicking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    setError("");
    return api("/topics/sort").then((q) => { setQueue(q); setPos(0); }).catch((e) => setError(e.message));
  }, []);
  useEffect(() => { load(); }, [load]);

  const card = queue?.cards[pos];
  const left = queue ? queue.total - done : 0;

  async function file(topic) {
    if (!card || busy) return;
    setBusy(true);
    setError("");
    const item = card.item;
    try {
      await api(`/items/${item.id}`, { method: "PATCH", body: { topic } });
      setDone((n) => n + 1);
      setQueue((q) => ({ ...q, cards: q.cards.filter((c) => c.item.id !== item.id) }));
      setPicking(false);
      notifyChanged();
      showToast({
        text: t("sort.filed", { name: t.topic(topic) }), action: t("undo.undo"), ms: 5000,
        onAction: async () => {
          await api(`/items/${item.id}`, { method: "PATCH", body: { topic: "Unsorted" } });
          notifyChanged();
          setDone((n) => n - 1);
          setQueue((q) => ({ ...q, cards: [card, ...q.cards.filter((c) => c.item.id !== item.id)] }));
          setPos(0);
        },
      });
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  }
  const skip = () => setPos((p) => p + 1);

  useEffect(() => {
    const onKey = (e) => {
      if (picking || !card || e.target.closest?.("input, textarea, select") || e.ctrlKey || e.metaKey || e.altKey) return;
      const n = Number(e.key);
      if (n >= 1 && n <= card.suggestions.length) { e.preventDefault(); file(card.suggestions[n - 1]); }
      if (e.key.toLowerCase() === "s" || e.key === "і" || e.key === "ы") { e.preventDefault(); skip(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const item = card?.item;
  const summary = item && (t.lang === "en" ? item.summary_en || item.summary : item.summary || item.summary_en);
  const finished = queue && !card;

  return (
    <>
      <div className="results-head">
        <button className="back" onClick={() => go("/library/Unsorted")}><Icon name="back" size={16} />{t.topic("Unsorted")}</button>
      </div>
      <h1 className="page-title">{t("sort.title")}</h1>
      <p className="page-sub">{queue ? (left > 0 ? t("sort.left", { items: t.n(left, "n.items") }) : t("sort.none")) : "\u00a0"}</p>
      {error && <p className="error">{error}</p>}

      {card && (
        <div className="sort-stage">
          <article className="card sort-card" key={item.id}>
            <div className="sort-card-head">
              <SourceIcon type={item.source_type} />
              <div className="item-body">
                <a className="item-title" href={itemHref(item)}>{item.title || item.url}</a>
                <div className="meta">
                  <span>{t.source(item.source_type)} · {t.ago(item.created_at)}</span>
                  <a className="src-link" href={item.url} target="_blank" rel="noreferrer"><Icon name="external" size={13} />{t("item.open")}</a>
                </div>
              </div>
            </div>
            {summary ? <p className="snippet summary sort-text">{summary}</p> : item.snippet && <p className="snippet sort-text">{item.snippet}</p>}
            {item.tags?.length > 0 && <div className="tags">{item.tags.map((k) => <span key={k} className="tag user-tag">#{k}</span>)}</div>}
            {item.note && <p className="note sort-note"><Icon name="note" size={15} /><span>{item.note}</span></p>}
          </article>

          <p className="sort-q">{t("sort.question")}</p>
          <div className="sort-choices">
            {card.suggestions.map((name, n) => (
              <button key={name} className={`sort-choice${n === 0 ? " primary" : ""}`} disabled={busy} onClick={() => file(name)}>
                <kbd aria-hidden="true">{n + 1}</kbd>{t.topic(name)}
              </button>
            ))}
            <button className="sort-choice" disabled={busy} onClick={() => setPicking(true)}><Icon name="tag" size={16} />{t("sort.other")}</button>
          </div>
          <div className="sort-foot">
            <button className="ghost" onClick={skip}>{t("sort.skip")} <kbd aria-hidden="true">S</kbd></button>
            <span className="muted small">{t("sort.keys")}</span>
          </div>
        </div>
      )}

      {finished && (
        <div className="card empty sort-done">
          <p>{queue.total - done > 0 ? t("sort.skipped", { items: t.n(queue.total - done, "n.items") }) : t("sort.allDone")}</p>
          <div className="dialog-actions sort-done-actions">
            {queue.total - done > 0 && <button onClick={() => { setDone(0); load(); }}>{t("sort.again")}</button>}
            <button className="primary" onClick={() => go("/library")}>{t("library.allTopics")}</button>
          </div>
        </div>
      )}

      {picking && <TopicDialog current="Unsorted" onConfirm={file} onCancel={() => setPicking(false)} />}
    </>
  );
}
