import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles/theme.css";
import "./styles/app.css";
import { App } from "./App";
import { connect, onEvent } from "./bridge";
import { useApp } from "./store";

onEvent((ev) => useApp.getState().apply(ev));

connect().then((snap) => {
  useApp.getState().hydrate(snap);
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
