// 旧会话（无 md 字段）的正文：Controller 当时生成的 Qt 富文本。
// 这里做白名单清洗 + 结构还原（• 行 → 列表，字号 div → 标题，monospace span → code），
// 再套用与 Markdown 相同的排版样式；链接点击走 focusNode / 外链。
import { memo, useMemo } from "react";
import { isNodePath, openLink } from "./links";
import "./markdown.css";

const ALLOWED = new Set([
  "B", "STRONG", "I", "EM", "U", "S", "DEL", "A", "SPAN", "DIV", "P", "BR", "TABLE", "THEAD", "TBODY", "TR", "TD", "TH",
  "SUB", "SUP", "CODE", "PRE", "UL", "OL", "LI", "H1", "H2", "H3", "H4", "H5", "HR", "IMG", "FONT", "SMALL", "BIG",
]);
const DROP = new Set(["SCRIPT", "STYLE", "IFRAME", "OBJECT", "EMBED", "LINK", "META", "FORM", "INPUT", "TEXTAREA", "BUTTON", "SVG"]);
const KEEP_STYLE = new Set(["font-style", "font-weight", "vertical-align", "font-size", "text-align", "letter-spacing"]);

function restructure(html: string): string {
  // Python _md_html 以 <br> 连接各行；把列表行 / 空行 还原成块结构
  const lines = html.split(/<br\s*\/?>/i);
  const out: string[] = [];
  let para: string[] = [];
  let list: { tag: "ul" | "ol"; items: string[] } | null = null;
  const flushPara = () => {
    if (para.length) out.push("<p>" + para.join("<br>") + "</p>");
    para = [];
  };
  const flushList = () => {
    if (list) out.push(`<${list.tag}>` + list.items.map((x) => `<li>${x}</li>`).join("") + `</${list.tag}>`);
    list = null;
  };
  for (const raw of lines) {
    const line = raw.trim();
    const bullet = /^(?:&nbsp;|\s)*•(?:&nbsp;|\s)*/.exec(line);
    const num = /^(?:&nbsp;|\s)*(\d+)\.\s+/.exec(line);
    if (!line) {
      flushPara();
      flushList();
    } else if (bullet) {
      flushPara();
      if (!list || list.tag !== "ul") { flushList(); list = { tag: "ul", items: [] }; }
      list.items.push(line.slice(bullet[0].length));
    } else if (num) {
      flushPara();
      if (!list || list.tag !== "ol") { flushList(); list = { tag: "ol", items: [] }; }
      list.items.push(line.slice(num[0].length));
    } else if (/^<(table|div)\b/i.test(line) && /<\/(table|div)>$/i.test(line)) {
      flushPara();
      flushList();
      out.push(line);
    } else {
      flushList();
      para.push(line);
    }
  }
  flushPara();
  flushList();
  return out.join("");
}

function clean(root: Element, doc: Document) {
  for (const el of Array.from(root.children)) {
    const tag = el.tagName;
    if (DROP.has(tag)) {
      el.remove();
      continue;
    }
    clean(el, doc);
    const style = (el.getAttribute("style") || "").toLowerCase();
    let repl: Element | null = null;
    if (tag === "SPAN" && /font-family\s*:\s*monospace/.test(style)) {
      repl = doc.createElement("code");
    } else if (tag === "DIV" && /font-size\s*:\s*(1[4-9])px/.test(style) && el.querySelector("b")) {
      const px = Number(/font-size\s*:\s*(\d+)px/.exec(style)?.[1] || 14);
      repl = doc.createElement(px >= 16 ? "h3" : px >= 15 ? "h4" : "h5");
      el.querySelectorAll("b").forEach((b) => b.replaceWith(...Array.from(b.childNodes)));
    } else if (!ALLOWED.has(tag)) {
      el.replaceWith(...Array.from(el.childNodes));
      continue;
    }
    if (repl) {
      repl.append(...Array.from(el.childNodes));
      el.replaceWith(repl);
      continue;
    }
    // 属性白名单
    for (const a of Array.from(el.attributes)) {
      const n = a.name.toLowerCase();
      if (n === "href" && tag === "A") continue;
      if (n === "src" && tag === "IMG" && /^(file|data|https?):/i.test(a.value)) continue;
      if (n === "colspan" || n === "rowspan" || n === "align") continue;
      if (n === "style") {
        const kept = a.value.split(";").map((s) => s.trim()).filter((d) => KEEP_STYLE.has(d.split(":")[0]?.trim().toLowerCase()));
        if (kept.length && tag !== "DIV" && tag !== "TD" && tag !== "TH" && tag !== "TABLE") el.setAttribute("style", kept.join(";"));
        else el.removeAttribute("style");
        continue;
      }
      el.removeAttribute(a.name);
    }
    if (tag === "A") {
      const h = el.getAttribute("href") || "";
      el.className = isNodePath(h) ? "md-node-link" : "md-link";
    }
    if (tag === "TABLE") {
      const wrap = doc.createElement("div");
      wrap.className = "md-table-wrap";
      el.replaceWith(wrap);
      wrap.append(el);
      // Qt 表格首行是 <tr><th>…</th></tr>：放进 thead
      const first = el.querySelector("tr");
      if (first && first.querySelector("th")) {
        const thead = doc.createElement("thead");
        thead.append(first);
        el.prepend(thead);
      }
    }
  }
}

const cache = new Map<string, string>();
export function sanitizeLegacyHtml(html: string): string {
  const hit = cache.get(html);
  if (hit !== undefined) return hit;
  // 旧数据里 _resolve_bare 会把纯数字节点名（"1"、"0"）误链接，甚至插进 table 属性里：先还原
  const fixed = html.replace(/<a href='[^'<>]*' style='text-decoration:none'>(\d+(?:\.\d+)?)<\/a>/g, "$1");
  const doc = new DOMParser().parseFromString(`<body><div id="r">${restructure(fixed)}</div></body>`, "text/html");
  const r = doc.getElementById("r")!;
  clean(r, doc);
  const out = r.innerHTML;
  if (cache.size > 300) cache.clear();
  cache.set(html, out);
  return out;
}

export const LegacyHtml = memo(function LegacyHtml({ html, variant = "prose" }: { html: string; variant?: "prose" | "compact" }) {
  const safe = useMemo(() => sanitizeLegacyHtml(html), [html]);
  return (
    <div className={`md md-${variant} md-legacy`} dangerouslySetInnerHTML={{ __html: safe }}
      onClick={(e) => {
        const a = (e.target as HTMLElement).closest("a");
        if (!a) return;
        e.preventDefault();
        openLink(a.getAttribute("href") || "");
      }} />
  );
});
