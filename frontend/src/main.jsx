import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import { captureShare } from "./share.js";
import "@fontsource-variable/onest";
import "@fontsource-variable/unbounded";
import "./styles.css";

captureShare(); // a link shared from another app (/share?…) waits in sessionStorage until Home saves it

if ("serviceWorker" in navigator && import.meta.env.PROD) {
  window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
}

createRoot(document.getElementById("root")).render(<App />);
