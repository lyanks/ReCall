import { useEffect, useState } from "react";

// Tiny hash router: #/, #/library, #/library/<topic>, #/item/<id>, #/profile, #/settings.
// A query after "?" keeps page state in the address, so Back and reload return to it:
// #/?q=<search>, #/library?q=<search>, #/library/<topic>?prep.
export function useRoute() {
  const read = () => window.location.hash.replace(/^#/, "") || "/";
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const on = () => { setRoute(read()); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

/** "/library?q=big%20o" -> { path: "/library", params: URLSearchParams("q=big o") } */
export function parseRoute(route) {
  const i = route.indexOf("?");
  return i < 0 ? { path: route, params: new URLSearchParams() }
    : { path: route.slice(0, i) || "/", params: new URLSearchParams(route.slice(i + 1)) };
}

export const go = (path) => { window.location.hash = path; };
/** Like go, but without a new history entry (the old address no longer exists, e.g. a renamed topic). */
export const replace = (path) => { window.location.replace(`#${path}`); };

/** The path with a search query (or without one when q is empty). */
export const withQuery = (path, q) => (q ? `${path}?${new URLSearchParams({ q })}` : path);
