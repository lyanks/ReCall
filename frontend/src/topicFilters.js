// Filters and sorting inside a topic (idea №14). They live in the address (#/library/<topic>?src=youtube&sort=old),
// so Back and reload keep them, like a search does.

export const SORTS = ["new", "old", "title", "source"];

/** { src: "" | source type, note: bool, sort } from the address. Unknown values fall back to the defaults. */
export function readFilters(params) {
  const sort = params.get("sort");
  return { src: params.get("src") || "", note: params.get("note") === "1", sort: SORTS.includes(sort) ? sort : "new" };
}

/** The query string for these filters, without the defaults ("" when nothing is set). */
export function filtersQuery({ src, note, sort }) {
  const p = new URLSearchParams();
  if (src) p.set("src", src);
  if (note) p.set("note", "1");
  if (sort && sort !== "new") p.set("sort", sort);
  return p.size ? `?${p}` : "";
}

const time = (i) => new Date(i.created_at).getTime() || 0;

/** The items the filters let through, in the chosen order. `sourceLabel` names a source for sorting by source. */
export function applyFilters(items, { src, note, sort }, sourceLabel = (s) => s, locale = undefined) {
  const list = items.filter((i) => (!src || i.source_type === src) && (!note || (i.note || "").trim()));
  const byNew = (a, b) => time(b) - time(a) || b.id - a.id;
  const title = (i) => (i.title || i.url || "").toLowerCase();
  const order = {
    new: byNew,
    old: (a, b) => -byNew(a, b),
    title: (a, b) => title(a).localeCompare(title(b), locale) || byNew(a, b),
    source: (a, b) => sourceLabel(a.source_type).localeCompare(sourceLabel(b.source_type), locale) || byNew(a, b),
  }[sort] || byNew;
  return list.sort(order);
}

/** Source types in these items with their counts, most common first. */
export function sourceCounts(items) {
  const counts = {};
  for (const i of items) counts[i.source_type] = (counts[i.source_type] || 0) + 1;
  return Object.entries(counts).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}
