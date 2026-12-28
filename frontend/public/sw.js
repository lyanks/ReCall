// Minimal service worker. It makes ReCall installable as an app, so that Android lists it in the Share menu
// (see share_target in manifest.webmanifest), and shows a short page instead of the browser's error when offline.
// It caches nothing, so every deploy is picked up on the next visit.
const OFFLINE = `<!doctype html><html lang="uk"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ReCall</title><body style="font-family:system-ui,sans-serif;background:#f6f3ec;color:#1c1b22;padding:32px;line-height:1.5">
<h1 style="font-size:22px">Немає інтернету</h1><p>ReCall потребує з'єднання. Спробуй ще раз, коли інтернет повернеться.</p>
<p style="color:#666">No internet connection. ReCall needs to be online, so try again in a moment.</p>
<button onclick="location.reload()" style="font:inherit;padding:8px 16px">Спробувати ще / Retry</button></body></html>`;

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("fetch", (event) => {
  if (event.request.mode !== "navigate") return; // assets and /api go straight to the network as usual
  event.respondWith(
    fetch(event.request).catch(() => new Response(OFFLINE, { headers: { "Content-Type": "text/html; charset=utf-8" } })),
  );
});
