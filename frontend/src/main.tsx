import "@fontsource-variable/geist/wght.css";
import "@fontsource-variable/geist-mono/wght.css";
import "@fontsource/instrument-serif/latin-400.css";
import "./index.css";
import { StrictMode } from "react";
import { createRoot, hydrateRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import { App } from "./App.tsx";

const root = document.getElementById("root");
if (!root) throw new Error("Root element #root not found");

const app = (
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>
);

// The homepage is pre-rendered at build time (scripts/prerender.mjs); hydrate it. Every
// other route is served the empty shell (app.html) and renders on the client.
if (root.firstElementChild) hydrateRoot(root, app);
else createRoot(root).render(app);
