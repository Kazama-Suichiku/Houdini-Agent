import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles/theme.css";
import "./styles/app.css";
import { App } from "./App";
import { QuickWindow } from "./quick/QuickWindow";
import { HoudiniPicker } from "./picker/HoudiniPicker";
import { ThemeSync } from "./ThemeSync";
import { TitleTooltips } from "./components/ui";
import { connect, onEvent } from "./bridge";
import { useApp } from "./store";

onEvent((ev) => useApp.getState().apply(ev));

connect().then((snap) => {
  useApp.getState().hydrate(snap);
});

// 路由：#quick = 快速指令窗（quick_window.py），否则主界面
const route = window.location.hash.replace(/^#/, "");
if (route) document.documentElement.classList.add(`route-${route}`);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ThemeSync />
    <TitleTooltips />
    {route === "quick" ? <QuickWindow /> : route === "picker" ? <HoudiniPicker /> : <App />}
  </StrictMode>,
);
