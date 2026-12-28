// Is the AI on (summaries, search by meaning)? /api/health says so; asked once per page load.
import { useEffect, useState } from "react";

const API = (import.meta.env.VITE_API_URL || "") + "/api";
let known = null; // true | false once the server answered
let pending = null;

function ask() {
  pending ??= fetch(`${API}/health`).then((r) => r.json()).then((h) => (known = Boolean(h.ai)))
    .catch(() => { pending = null; return null; }); // offline: ask again next time
  return pending;
}

/** true / false, or null while we don't know yet (show the neutral wording then). */
export function useAiEnabled() {
  const [ai, setAi] = useState(known);
  useEffect(() => { if (known === null) ask().then((v) => v !== null && setAi(v)); }, []);
  return ai;
}
