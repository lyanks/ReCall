import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import { useOnChanged } from "./toast.jsx";

// While a card is processing: ask every 1.5 s, then slower (up to every 10 s). The server turns a card whose job
// was lost into "failed" after 10 minutes, so polling ends; the cap below is only a safety net.
const FIRST_DELAY = 1500;
const MAX_DELAY = 10_000;
const GIVE_UP_AFTER = 15 * 60_000;

/** Loads items (optionally a search or the N most recent) and refreshes while any are processing. */
export function useItems({ q = "", limit, topic } = {}) {
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");
  const poll = useRef(null); // { started, delay } while waiting for processing cards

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

  useEffect(() => { setItems(null); poll.current = null; load(); }, [load]);

  const processing = items?.some((i) => i.status === "processing");
  useEffect(() => {
    if (!processing) { poll.current = null; return; }
    const p = (poll.current ??= { started: Date.now(), delay: FIRST_DELAY });
    if (Date.now() - p.started > GIVE_UP_AFTER) return;
    const t = setTimeout(load, p.delay);
    p.delay = Math.min(p.delay * 1.5, MAX_DELAY);
    return () => clearTimeout(t);
  }, [items, processing, load]);

  // after the user adds or changes something, check quickly again
  const reload = useCallback(() => { poll.current = null; return load(); }, [load]);
  useOnChanged(reload); // e.g. "Undo" on a deleted material, pressed after leaving the page it was on

  return { items, setItems, error, reload };
}
