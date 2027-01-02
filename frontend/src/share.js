// Saving from the phone's Share menu (Web Share Target, Android).
// The installed app is listed in the Share menu; Android opens /share?title=…&text=…&url=… (manifest.webmanifest).
// main.jsx calls captureShare() before the app renders: it keeps the link in sessionStorage and moves to #/,
// so it survives signing in, and Home saves it with an automatic topic, like a pasted link.
import { useEffect, useState } from "react";

const KEY = "recall_share";
const URL_RE = /https?:\/\/[^\s<>"'«»]+/i;

/** The link in what an app shared. Many apps (YouTube, TikTok, Instagram) put it in `text`, after a title. */
export function extractUrl({ url = "", text = "", title = "" } = {}) {
  for (const part of [url, text, title]) {
    const m = (part || "").match(URL_RE);
    if (m) return m[0].replace(/[.,;:!?)\]]+$/, ""); // punctuation that ends a sentence is not part of the link
  }
  return "";
}

export function captureShare(loc = window.location) {
  if (loc.pathname.replace(/\/+$/, "") !== "/share") return;
  const p = new URLSearchParams(loc.search);
  const shared = { url: p.get("url") || "", text: p.get("text") || "", title: p.get("title") || "" };
  // from=bm: the browser button from Settings (idea №22), not the phone's Share menu
  sessionStorage.setItem(KEY, JSON.stringify({ url: extractUrl(shared), text: shared.text || shared.title, from: p.get("from") || "" }));
  window.history.replaceState(null, "", "/#/");
}

/** The shared link waiting to be saved, once: reading it removes it. */
export function takeShare() {
  const raw = sessionStorage.getItem(KEY);
  if (!raw) return null;
  sessionStorage.removeItem(KEY);
  try { return JSON.parse(raw); } catch { return null; }
}

// ---- installing the app (needed before Android shows it in the Share menu) ----
let installEvent = null;
const installListeners = new Set();
if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault(); // we offer our own button in Settings
    installEvent = e;
    installListeners.forEach((cb) => cb());
  });
  window.addEventListener("appinstalled", () => { installEvent = null; installListeners.forEach((cb) => cb()); });
}

export const isInstalled = () => window.matchMedia?.("(display-mode: standalone)").matches || window.navigator.standalone === true;
export const isIOS = () => /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);

/** { canInstall, install } — canInstall is true when the browser lets us show its install dialog. */
export function useInstall() {
  const [, rerender] = useState(0);
  useEffect(() => {
    const cb = () => rerender((n) => n + 1);
    installListeners.add(cb);
    return () => installListeners.delete(cb);
  }, []);
  async function install() {
    if (!installEvent) return;
    installEvent.prompt();
    await installEvent.userChoice.catch(() => null);
    installEvent = null;
    installListeners.forEach((cb) => cb());
  }
  return { canInstall: !!installEvent, install };
}
