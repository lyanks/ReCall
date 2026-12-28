import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api.js";

// While a card is processing: ask every 1.5 s for the first minute, then every 5 s, and give up after
// 12 minutes (the server marks a card failed after 10). A newly processing card starts the clock again.
const FAST_MS = 1500;
const SLOW_MS = 5000;
const FAST_FOR_MS = 60_000;
const GIVE_UP_MS = 12 * 60_000;

/** Loads items (optionally a search or the N most recent) and refreshes while any are processing. */
export function useItems({ q = "", limit, topic } = {}) {
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (limit) params.set("limit", limit);
    if (topic) params.set("topic", topic);
    try {
      setItems(await api(`/items${params.size ? `?${params}` : ""}`));
      setError("");
    } catch (err) {
      setError(err.message);
    }
  }, [q, limit, topic]);

  useEffect(() => { setItems(null); load(); }, [load]);

  const processingIds = (items || []).filter((i) => i.status === "processing").map((i) => i.id).join(",");
  const since = useRef(null);
  useEffect(() => { since.current = processingIds ? Date.now() : null; }, [processingIds]);
  useEffect(() => {
    if (!processingIds) return;
    const waited = Date.now() - (since.current ?? Date.now());
    if (waited > GIVE_UP_MS) return;
    const t = setTimeout(load, waited < FAST_FOR_MS ? FAST_MS : SLOW_MS);
    return () => clearTimeout(t);
  }, [items, processingIds, load]);

  return { items, error, reload: load };
}
