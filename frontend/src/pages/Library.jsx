import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { ItemList } from "../components/ItemList.jsx";
import { ConfirmDialog, Dialog } from "../components/Dialog.jsx";
import { TopicDialog } from "../components/TopicDialog.jsx";
import { SearchBar } from "../components/SearchBar.jsx";
import { go, replace, withQuery } from "../router.js";
import { Icon, SourceIcon } from "../components/Icons.jsx";
import { useT } from "../i18n.jsx";
import { useItems } from "../useItems.js";
import { notifyChanged, showToast, useOnChanged } from "../toast.jsx";
import { SearchResults } from "./Home.jsx";

function TopicGrid({ topics }) {
  const t = useT();
  return (
    <div className="topic-grid">
      {[...topics.filter((x) => x.name !== "Unsorted"), ...topics.filter((x) => x.name === "Unsorted")].map((x) => (
        <a key={x.name} className={`card topic-tile${x.name === "Unsorted" ? " unsorted" : ""}`} href={`#/library/${encodeURIComponent(x.name)}`}
          onClick={(e) => { e.preventDefault(); go(`/library/${encodeURIComponent(x.name)}`); }}>
          <span className="topic-head">
            <span className="topic-name">{t.topic(x.name)}</span>
            <span className="topic-num" aria-hidden="true">{x.count}</span>
          </span>
          <span className="topic-count">{t.n(x.count, "n.items")}</span>
          {x.learned + x.review > 0 && (
            <span className="tile-progress" title={t("prep.tile", { done: x.learned, total: x.count })}>
              <ProgressBar total={x.count} learned={x.learned} review={x.review} />
              <span className="muted small">{t("prep.tile", { done: x.learned, total: x.count })}</span>
            </span>
          )}
          <span className="topic-foot">
            <span className="src-badges" aria-label={`${t("library.sources")}: ${Object.keys(x.sources).map((s) => t.sources(s)).join(", ")}`}>
              {Object.keys(x.sources).map((s) => (
                <SourceIcon key={s} type={s} size={14} className="src-badge" />
              ))}
            </span>
            <span className="muted small">{t.ago(x.latest)}</span>
          </span>
        </a>
      ))}
    </div>
  );
}

/** Learned (solid) and to-review (highlighter) parts of a topic. */
function ProgressBar({ total, learned, review }) {
  const pct = (n) => `${total ? (100 * n) / total : 0}%`;
  return (
    <span className="progress" role="img" aria-hidden="true">
      <span className="progress-learned" style={{ width: pct(learned) }} />
      <span className="progress-review" style={{ width: pct(review) }} />
    </span>
  );
}

/** Exam prep header: how much of the topic is learned, and a way to start over. */
function PrepSummary({ items, onReset }) {
  const t = useT();
  const count = (s) => items.filter((i) => (i.study || "new") === s).length;
  const learned = count("learned"), review = count("review"), todo = count("new");
  return (
    <div className="card prep-summary">
      <div className="prep-numbers">
        <strong>{t("prep.progress", { done: learned, total: items.length })}</strong>
        <span className="muted">{learned === items.length ? t("prep.allDone")
          : [review && t("prep.toReview", { n: review }), todo && t("prep.todo", { n: todo })].filter(Boolean).join(" · ")}</span>
      </div>
      <span className="prep-bar"><ProgressBar total={items.length} learned={learned} review={review} /></span>
      <div className="prep-foot">
        <span className="muted small">{t("prep.hint")}</span>
        {learned + review > 0 && <button className="ghost" onClick={onReset}><Icon name="repeat" size={16} />{t("prep.reset")}</button>}
      </div>
    </div>
  );
}

/** Rename, merge into another topic, or delete a topic, each in one step. Materials are never deleted here. */
function TopicTools({ topic, count }) {
  const t = useT();
  const [open, setOpen] = useState(""); // "" | "rename" | "merge" | "delete"
  const [name, setName] = useState("");
  const [mergeInto, setMergeInto] = useState(null); // existing topic the new name matches
  const [topics, setTopics] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const unsorted = topic === "Unsorted";
  useEffect(() => { if (open === "rename") api("/topics").then(setTopics).catch(() => {}); }, [open]);

  const close = () => { setOpen(""); setMergeInto(null); setError(""); };
  async function rename(to) {
    setBusy(true);
    setError("");
    try {
      const r = await api("/topics/rename", { method: "POST", body: { name: topic, to } });
      close();
      replace(`/library/${encodeURIComponent(r.name)}`); // the old address has no materials now
      notifyChanged();
      showToast({ text: t(mergeInto || open === "merge" ? "topics.merged" : "topics.renamed", { name: t.topic(r.name) }), ms: 4000 });
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  }
  async function remove() {
    try {
      const r = await api("/topics/delete", { method: "POST", body: { name: topic } });
      close();
      replace("/library");
      notifyChanged();
      showToast({ text: t("topics.deleted", { items: t.n(r.moved, "n.items") }) });
    } catch (err) {
      close();
      showToast({ text: err.message, error: true });
    }
  }
  function submitRename(e) {
    e.preventDefault();
    const typed = name.trim();
    if (!typed || typed === t.topic(topic) || typed === topic) return close();
    // the name of a topic that exists ("Без теми", "алгоритми"): that is a merge, ask first
    const lower = typed.toLowerCase();
    const same = topics.find((x) => x.name !== topic && (x.name.toLowerCase() === lower || t.topic(x.name).toLowerCase() === lower));
    if (same && !mergeInto) return setMergeInto(same);
    rename(same ? same.name : typed);
  }

  return (
    <div className="topic-tools">
      <button className="ghost" onClick={() => { setName(t.topic(topic)); setOpen("rename"); }}>
        <Icon name="pencil" size={16} />{t(unsorted ? "topics.name" : "topics.rename")}
      </button>
      <button className="ghost" onClick={() => setOpen("merge")}><Icon name="merge" size={16} />{t("topics.merge")}</button>
      {!unsorted && (
        <button className="ghost icon-danger" onClick={() => setOpen("delete")}><Icon name="trash" size={16} />{t("topics.delete")}</button>
      )}

      {open === "rename" && (
        <Dialog title={t(unsorted ? "topics.nameTitle" : "topics.renameTitle")} onClose={close}>
          {unsorted && <p className="muted">{t("topics.nameHint", { items: t.n(count, "n.items") })}</p>}
          <form onSubmit={submitRename}>
            <label className="field">{t("topics.newName")}
              <input autoFocus value={name} maxLength={120} onChange={(e) => { setName(e.target.value); setMergeInto(null); }} />
            </label>
            {mergeInto && (
              <p className="dup-note small">{t("topics.exists", { name: t.topic(mergeInto.name), items: t.n(count, "n.items") })}</p>
            )}
            {error && <p className="error">{error}</p>}
            <div className="dialog-actions">
              <button type="button" onClick={close}>{t("common.cancel")}</button>
              <button className="primary" disabled={busy || !name.trim()}>
                {busy ? t("common.wait") : mergeInto ? t("topics.mergeConfirm") : t("common.save")}
              </button>
            </div>
          </form>
        </Dialog>
      )}
      {open === "merge" && (
        <TopicDialog existingOnly current={topic} title={t("topics.mergeTitle", { name: t.topic(topic) })}
          hint={t("topics.mergeHint", { items: t.n(count, "n.items"), name: t.topic(topic) })}
          onConfirm={rename} onCancel={close} />
      )}
      {open === "delete" && (
        <ConfirmDialog danger title={t("topics.deleteTitle", { name: t.topic(topic) })}
          message={t("topics.deleteText", { items: t.n(count, "n.items") })}
          confirmLabel={t("topics.deleteConfirm")} onConfirm={remove} onCancel={close} />
      )}
    </div>
  );
}

function TopicView({ topic, prep }) {
  const t = useT();
  const { items, setItems, error, reload } = useItems({ topic });
  const [resetting, setResetting] = useState(false);
  const [studyError, setStudyError] = useState("");
  const base = `/library/${encodeURIComponent(topic)}`;
  // after moving the last item out of this topic, go back to the grid
  useEffect(() => { if (items && items.length === 0) go("/library"); }, [items]);

  // marks show at once; the server's answer (or a reload after an error) settles it
  async function study(item, mark) {
    setStudyError("");
    setItems((list) => list.map((i) => (i.id === item.id ? { ...i, study: mark } : i)));
    try {
      await api(`/items/${item.id}`, { method: "PATCH", body: { study: mark } });
    } catch (err) {
      setStudyError(err.message);
      reload();
    }
  }

  async function reset() {
    await api("/topics/study/reset", { method: "POST", body: { name: topic } });
    setResetting(false);
    reload();
  }

  return (
    <>
      <div className="results-head">
        <button className="back" onClick={() => go("/library")}><Icon name="back" size={16} />{t("library.allTopics")}</button>
      </div>
      <h1 className="page-title">{t.topic(topic)} {items && <span className="muted">({items.length})</span>}</h1>
      {items?.length > 0 && <TopicTools topic={topic} count={items.length} />}
      <div className="segmented view-switch" role="radiogroup" aria-label={t("prep.mode")}>
        <button role="radio" aria-checked={!prep} className={prep ? "" : "active"} onClick={() => go(base)}>
          {t("prep.all")}
        </button>
        <button role="radio" aria-checked={prep} className={prep ? "active" : ""} onClick={() => go(`${base}?prep`)}>
          <Icon name="target" size={16} />{t("prep.mode")}
        </button>
      </div>
      {error && <p className="error">{error}</p>}
      {studyError && <p className="error">{studyError}</p>}
      {prep && items?.length > 0 && <PrepSummary items={items} onReset={() => setResetting(true)} />}
      {items && <ItemList items={items} prep={prep} onStudy={study} onChanged={reload} />}
      {resetting && (
        <ConfirmDialog title={t("prep.resetTitle")} message={t("prep.resetText")} confirmLabel={t("prep.resetConfirm")}
          onConfirm={reset} onCancel={() => setResetting(false)} />
      )}
    </>
  );
}

export function Library({ topic, prep, q = "" }) {
  const t = useT();
  const [topics, setTopics] = useState(null);
  const [error, setError] = useState("");
  const loadTopics = () => api("/topics").then(setTopics).catch((e) => setError(e.message));
  useEffect(() => { if (!topic && !q) loadTopics(); }, [topic, q]);
  useOnChanged(useCallback(() => { if (!topic) loadTopics(); }, [topic]));

  if (topic) return <TopicView topic={topic} prep={prep} />;
  const total = topics?.reduce((n, t) => n + t.count, 0);

  return (
    <>
      <h1 className="page-title">{t("library.title")}</h1>
      <p className="page-sub">{topics ? t("library.summary", { items: t.n(total, "n.items"), topics: t.n(topics.length, "n.inTopics") }) : "\u00a0"}</p>
      <SearchBar key={q} initial={q} onSearch={(text) => go(withQuery("/library", text))} placeholder={t("library.search")} />
      {q ? (
        <SearchResults q={q} onBack={() => go("/library")} backLabel={t("library.back")} />
      ) : (
        <>
          {error && <p className="error">{error}</p>}
          {topics?.length === 0 && <p className="muted empty">{t("library.empty")}</p>}
          {topics && <TopicGrid topics={topics} />}
        </>
      )}
    </>
  );
}
