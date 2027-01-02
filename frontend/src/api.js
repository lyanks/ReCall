import { getIdToken } from "./auth.js";

const API = (import.meta.env.VITE_API_URL || "") + "/api";

export async function api(path, { method = "GET", body, form } = {}) {
  // form = FormData (file upload): the browser sets the multipart Content-Type itself
  const headers = form ? {} : { "Content-Type": "application/json" };
  const token = await getIdToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(API + path, { method, headers, body: form || (body ? JSON.stringify(body) : undefined) });
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = data.detail;
    const detail = Array.isArray(d) ? d.map((x) => x.msg).join(", ") : d?.message ?? d;
    const err = new Error(detail || `Request failed (${res.status})`);
    err.code = d?.code || (res.status === 413 ? "too_large" : undefined); // translated in the UI
    err.data = d; // e.g. the material already saved, for code "duplicate"
    throw err;
  }
  return data;
}

/** A file from the API (e.g. the library export): fetched with the sign-in token, then saved by the browser. */
export async function download(path, fallbackName = "download") {
  const token = await getIdToken();
  const res = await fetch(API + path, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new Error(`Request failed (${res.status})`);
  const name = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(res.headers.get("content-disposition") || "")?.[1];
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name ? decodeURIComponent(name) : fallbackName });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30_000);
}
