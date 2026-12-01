import { useEffect } from "react";
import { useApp, useCtl } from "./store";
import { callWindow } from "./bridge";

/** 把 Controller 的外观设置映射到 <html data-*>（theme.css 据此切换令牌），
 *  独立 App 下同步无边框窗口的原生深/浅色边框。 */
export function ThemeSync() {
  const appTheme = useCtl<string>("appTheme") || "graphite";
  const accent = useCtl<string>("accentKey") || "warm";
  const font = useCtl<string>("fontFamilyKey") || "editorial";
  const density = useCtl<string>("densityKey") || "normal";
  const scale = useCtl<number>("fontScale") || 1;
  const hasWindow = useApp((s) => !!s.win);
  useEffect(() => {
    const r = document.documentElement;
    const light = appTheme === "day";
    r.dataset.theme = light ? "light" : "dark";
    r.dataset.tone = light ? "" : appTheme;
    r.dataset.accent = accent;
    r.dataset.font = font;
    r.dataset.density = density;
    r.style.setProperty("--scale", String(scale));
  }, [appTheme, accent, font, density, scale]);
  useEffect(() => {
    if (hasWindow) callWindow("setDarkMode", appTheme !== "day").catch(() => undefined);
  }, [appTheme, hasWindow]);
  return null;
}
