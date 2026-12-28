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

  // While search results wait for a card to finish, ask only for the cards' state. Running the search again
  // would cost an AI call each time; the plain list costs none. Results keep their order, cards are updated in place.
  const refreshCards = useCallback(async () => {
    const params = new URLSearchParams();
    if (topic) params.set("topic", topic);
    try {
      const fresh = await api(`/items${params.size ? `?${params}` : ""}`);
      const byId = new Map(fresh.map((i) => [i.id, i]));
      setItems((prev) => prev && prev.filter((i) => byId.has(i.id)).map((i) => ({ ...byId.get(i.id), snippet: i.snippet })));
      setError("");
    } catch (err) {
      setError(err.message);
    }
  }, [topic]);

  const processing = items?.some((i) => i.status === "processing");
  useEffect(() => {
    if (!processing) { poll.current = null; return; }
    const p = (poll.current ??= { started: Date.now(), delay: FIRST_DELAY });
    if (Date.now() - p.started > GIVE_UP_AFTER) return;
    const t = setTimeout(q ? refreshCards : load, p.delay);
    p.delay = Math.min(p.delay * 1.5, MAX_DELAY);
    return () => clearTimeout(t);
  }, [items, processing, load, q, refreshCards]);

  // after the user adds or changes something, check quickly again
  const reload = useCallback(() => { poll.current = null; return load(); }, [load]);
  // a change made elsewhere (a delete, its "Undo", a renamed topic); search results only update their cards,
  // so no AI call is spent on running the search again
  const onChanged = useCallback(() => (q ? refreshCards() : reload()), [q, refreshCards, reload]);
  useOnChanged(onChanged);

  return { items, setItems, error, reload };
}
