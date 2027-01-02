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
import { applyFilters, filtersQuery, readFilters, SORTS, sourceCounts } from "../topicFilters.js";

function TopicGrid({ topics }) {
  const t = useT();
  return (
    <div className="topic-grid">
      {[...topics.filter((x) => x.name !== "Unsorted"), ...topics.filter((x) => x.name === "Unsorted")].map((x) => (
        <a key={x.name} className={`card topic-tile${x.name === "Unsorted" ? " unsorted" : ""}`} href={`#/library/${encodeURIComponent(x.name)}`}
          onClick={(e) => { e.preventDefault(); go(`/library/${encodeURIComponent(x.name)}`); }}>
          <span className="topic-head">
            <span className="topic-name">{t.topic(x.name)}{x.shared && <span className="shared-badge" title={t("share.badge")} aria-label={t("share.badge")}><Icon name="share" size={13} /></span>}</span>
            <span className="topic-num" aria-hidden="true">{x.count}</span>
          </span>
          <span className="topic-count">{t.n(x.count, "n.items")}</span>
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

/** Rename, merge into another topic, or delete a topic, each in one step. Materials are never deleted here. */
function TopicTools({ topic, count }) {
  const t = useT();
  const [open, setOpen] = useState(""); // "" | "rename" | "merge" | "share" | "delete"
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
      {unsorted && (
        <button className="primary" onClick={() => go("/sort")}><Icon name="inbox" size={16} />{t("sort.start")}</button>
      )}
      <button className="ghost" onClick={() => setOpen("merge")}><Icon name="merge" size={16} />{t("topics.merge")}</button>
      {!unsorted && (
        <button className="ghost" onClick={() => setOpen("share")}><Icon name="share" size={16} />{t("share.button")}</button>
      )}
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
      {open === "share" && <ShareDialog topic={topic} onClose={close} />}
      {open === "delete" && (
        <ConfirmDialog danger title={t("topics.deleteTitle", { name: t.topic(topic) })}
          message={t("topics.deleteText", { items: t.n(count, "n.items") })}
          confirmLabel={t("topics.deleteConfirm")} onConfirm={remove} onCancel={close} />
      )}
    </div>
  );
}

/** View-only link to this topic (idea №23): off until turned on here; can be switched off again. */
function ShareDialog({ topic, onClose }) {
  const t = useT();
  const [token, setToken] = useState(undefined); // undefined = loading, null = off
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    api(`/topics/share?${new URLSearchParams({ name: topic })}`).then((r) => setToken(r.token)).catch((e) => setError(e.message));
  }, [topic]);
  const link = token ? `${window.location.origin}/#/s/${token}` : "";

  async function run(fn) {
    setBusy(true);
    setError("");
    try { await fn(); } catch (err) { setError(err.message); } finally { setBusy(false); }
  }
  const turnOn = () => run(async () => {
    setToken((await api("/topics/share", { method: "POST", body: { name: topic } })).token);
    notifyChanged();
  });
  const turnOff = () => run(async () => {
    await api("/topics/unshare", { method: "POST", body: { name: topic } });
    setToken(null);
    setCopied(false);
    notifyChanged();
    showToast({ text: t("share.offDone"), ms: 4000 });
  });
  async function copy() {
    try { await navigator.clipboard.writeText(link); setCopied(true); } catch { document.getElementById("share-link")?.select(); }
  }

  return (
    <Dialog title={t("share.title", { name: t.topic(topic) })} onClose={onClose}>
      {token === undefined && !error && <p className="muted">{t("common.wait")}</p>}
      {token === null && (
        <>
          <p>{t("share.intro")}</p>
          <ul className="share-facts muted small">
            <li>{t("share.factSee")}</li>
            <li>{t("share.factNotes")}</li>
            <li>{t("share.factOff")}</li>
          </ul>
        </>
      )}
      {token && (
        <>
          <p>{t("share.on")}</p>
          <div className="row share-row">
            <input id="share-link" readOnly value={link} onFocus={(e) => e.target.select()} aria-label={t("share.link")} />
            <button className="primary" onClick={copy}><Icon name="copy" size={16} />{copied ? t("share.copied") : t("share.copy")}</button>
          </div>
          <p className="muted small">{t("share.factNotes")}</p>
        </>
      )}
      {error && <p className="error">{error}</p>}
      <div className="dialog-actions">
        {token && <button className="danger" disabled={busy} onClick={turnOff}>{t("share.off")}</button>}
        <button onClick={onClose}>{t("share.close")}</button>
        {token === null && <button className="primary" disabled={busy} onClick={turnOn}>{busy ? t("common.wait") : t("share.turnOn")}</button>}
      </div>
    </Dialog>
  );
}

/** Source chips, "with my note" and the order (idea №14). Only shown when there is something to choose from. */
function TopicFilters({ items, filters, onChange }) {
  const t = useT();
  const sources = sourceCounts(items);
  const withNotes = items.filter((i) => (i.note || "").trim()).length;
  const set = (patch) => onChange({ ...filters, ...patch });
  return (
    <div className="topic-filters" role="group" aria-label={t("filters.label")}>
      {sources.length > 1 && (
        <div className="chips-row">
          <button className={`filter-chip${!filters.src ? " active" : ""}`} aria-pressed={!filters.src} onClick={() => set({ src: "" })}>
            {t("filters.all")} <span className="muted">{items.length}</span>
          </button>
          {sources.map(([src, n]) => (
            <button key={src} className={`filter-chip${filters.src === src ? " active" : ""}`} aria-pressed={filters.src === src}
              onClick={() => set({ src: filters.src === src ? "" : src })}>
              <SourceIcon type={src} size={13} className="chip-src" />{t.sources(src)} <span className="muted">{n}</span>
            </button>
          ))}
        </div>
      )}
      <div className="filters-side">
        {withNotes > 0 && (
          <button className={`filter-chip${filters.note ? " active" : ""}`} aria-pressed={filters.note} onClick={() => set({ note: !filters.note })}>
            <Icon name="note" size={13} />{t("filters.withNote")} <span className="muted">{withNotes}</span>
          </button>
        )}
        <label className="sort-select">
          <Icon name="sort" size={15} />
          <span className="sr-only">{t("filters.sort")}</span>
          <select value={filters.sort} onChange={(e) => set({ sort: e.target.value })} aria-label={t("filters.sort")}>
            {SORTS.map((s) => <option key={s} value={s}>{t(`filters.sort.${s}`)}</option>)}
          </select>
        </label>
      </div>
    </div>
  );
}

function TopicView({ topic, params }) {
  const t = useT();
  const { items, error, reload } = useItems({ topic });
  // after moving the last item out of this topic, go back to the grid
  useEffect(() => { if (items && items.length === 0) go("/library"); }, [items]);
  const filters = readFilters(params);
  const setFilters = (f) => replace(`/library/${encodeURIComponent(topic)}${filtersQuery(f)}`);
  const shown = items && applyFilters(items, filters, t.sources, t.lang);
  const filtered = Boolean(filters.src || filters.note);

  return (
    <>
      <div className="results-head">
        <button className="back" onClick={() => go("/library")}><Icon name="back" size={16} />{t("library.allTopics")}</button>
      </div>
      <h1 className="page-title">{t.topic(topic)} {items && <span className="muted">({filtered ? `${shown.length} / ${items.length}` : items.length})</span>}</h1>
      {items?.length > 0 && <TopicTools topic={topic} count={items.length} />}
      {items?.length > 1 && <TopicFilters items={items} filters={filters} onChange={setFilters} />}
      {error && <p className="error">{error}</p>}
      {shown?.length === 0 && items.length > 0 && (
        <p className="muted empty">{t("filters.none")} <button className="link" onClick={() => setFilters({ sort: filters.sort })}>{t("filters.reset")}</button></p>
      )}
      {shown && <ItemList items={shown} onChanged={reload} />}
    </>
  );
}

export function Library({ topic, q = "", params = new URLSearchParams() }) {
  const t = useT();
  const [topics, setTopics] = useState(null);
  const [error, setError] = useState("");
  const loadTopics = () => api("/topics").then(setTopics).catch((e) => setError(e.message));
  useEffect(() => { if (!topic && !q) loadTopics(); }, [topic, q]);
  useOnChanged(useCallback(() => { if (!topic) loadTopics(); }, [topic]));

  if (topic) return <TopicView topic={topic} params={params} />;
  const total = topics?.reduce((n, t) => n + t.count, 0);
  const unsorted = topics?.find((x) => x.name === "Unsorted")?.count || 0;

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
          {unsorted > 0 && topics.length > 1 && (
            <a className="card sort-banner" href="#/sort">
              <Icon name="inbox" size={18} />
              <span>{t("sort.banner", { items: t.n(unsorted, "n.items") })}</span>
              <span className="sort-banner-go">{t("sort.start")}<Icon name="arrow" size={15} /></span>
            </a>
          )}
          {topics && <TopicGrid topics={topics} />}
        </>
      )}
    </>
  );
}
