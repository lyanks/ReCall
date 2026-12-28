// Short messages at the bottom of the screen, e.g. "Deleted · Undo". One at a time; a new one replaces the old.
import { useEffect, useState } from "react";
import { useT } from "./i18n.jsx";

let current = null;
const listeners = new Set();
const emit = () => listeners.forEach((fn) => fn(current));

/** showToast({ text, action, onAction, ms }): action = button label; the toast hides after ms. */
export function showToast(toast) {
  current = { id: Date.now() + Math.random(), ms: 7000, ...toast };
  emit();
}

export function hideToast(id) {
  if (!current || (id && current.id !== id)) return;
  current = null;
  emit();
}

// Pages that show materials listen for this, so a change made elsewhere (an undo after leaving the page,
// a topic renamed) shows up without a reload.
const CHANGED = "recall:changed";
export const notifyChanged = () => window.dispatchEvent(new Event(CHANGED));
export function useOnChanged(fn) {
  useEffect(() => {
    window.addEventListener(CHANGED, fn);
    return () => window.removeEventListener(CHANGED, fn);
  }, [fn]);
}

export function Toaster() {
  const t = useT();
  const [toast, setToast] = useState(current);
  const [busy, setBusy] = useState(false);
  useEffect(() => { listeners.add(setToast); return () => listeners.delete(setToast); }, []);
  useEffect(() => {
    if (!toast) return;
    setBusy(false);
    const timer = setTimeout(() => hideToast(toast.id), toast.ms);
    return () => clearTimeout(timer);
  }, [toast]);
  if (!toast) return null;

  async function act() {
    setBusy(true);
    try {
      await toast.onAction();
      hideToast(toast.id);
    } catch (err) {
      showToast({ text: toast.failText || err.message, error: true });
    }
  }

  return (
    <div className={`toast${toast.error ? " toast-error" : ""}`} role="status" aria-live="polite" key={toast.id}>
      <span className="toast-text">{toast.text}</span>
      {toast.action && <button className="toast-action" disabled={busy} onClick={act}>{toast.action}</button>}
      <button className="toast-close" aria-label={t("share.close")} onClick={() => hideToast(toast.id)}>×</button>
    </div>
  );
}
