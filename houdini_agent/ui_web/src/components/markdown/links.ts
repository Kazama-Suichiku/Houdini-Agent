// 链接与剪贴板：节点路径 → focusNode；hagent://panel/<id> → 打开场景面板；外链 → 系统浏览器（openExternalUrl）。
import { call, emitLocal, mockMode } from "../../bridge";
import { pushToast } from "../ui";

export const NODE_PATH_RE = /^\/(?:obj|out|mat|stage|ch|shop|tasks|img)(?:\/[\w.\-]+)+\/?$/;
/** 在普通文本里寻找节点路径（前面不能紧贴字母数字或斜杠） */
export const NODE_PATH_SCAN = /(?<![\w/])\/(?:obj|out|mat|stage|ch|shop|tasks|img)(?:\/[\w.\-]+)+/g;

export function isNodePath(s: string | undefined | null): boolean {
  return !!s && NODE_PATH_RE.test(s.trim());
}

export function focusNode(path: string) {
  call("focusNode", path.trim()).catch(() => undefined);
}

/** Agent 回复里的面板直达链接：hagent://panel/<面板 id 或标题>，hagent://panels 打开面板页 */
export const PANEL_LINK_RE = /^hagent:\/\/panels?(?:\/(.*))?$/i;

export function openLink(href: string) {
  if (!href) return;
  if (isNodePath(href)) return focusNode(href);
  const pm = PANEL_LINK_RE.exec(href);
  if (pm) {
    let id = pm[1] || "";
    try {
      id = decodeURIComponent(id);
    } catch {
      /* 保持原样 */
    }
    emitLocal("ui:open-panel", { name: "panels", panel: id.replace(/\/+$/, "") });
    return;
  }
  if (/^(https?:|mailto:)/i.test(href)) {
    call("openExternalUrl", href).catch(() => window.open(href, "_blank", "noopener"));
  }
}

/** 复制文本：走 Controller（Qt 剪贴板，Houdini 内也可用）；mock / 失败时退回浏览器剪贴板 */
export async function copyText(text: string, toast = true): Promise<boolean> {
  let ok = false;
  if (!mockMode) {
    try {
      ok = !!(await call<boolean>("copyToClipboard", text));
    } catch {
      ok = false;
    }
  }
  if (!ok) {
    try {
      await navigator.clipboard.writeText(text);
      ok = true;
    } catch {
      ok = false;
    }
  }
  if (toast && ok && mockMode) pushToast("已复制到剪贴板");
  return ok;
}

/** file:///C:/x.png 或 C:\x.png → 可用于 <img> 的 URL */
export function fileUrl(p: string | undefined | null): string {
  const s = String(p || "");
  if (!s) return "";
  if (/^(file|https?|data|blob):/i.test(s)) return s;
  return "file:///" + s.replace(/\\/g, "/").replace(/^\/+/, "");
}
