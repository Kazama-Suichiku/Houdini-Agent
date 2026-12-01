// highlight.js 核心 + 按需注册的语言。VEX 用自定义的类 C 语法（带 @属性）。
import hljs from "highlight.js/lib/core";
import c from "highlight.js/lib/languages/c";
import python from "highlight.js/lib/languages/python";
import json from "highlight.js/lib/languages/json";
import bash from "highlight.js/lib/languages/bash";
import powershell from "highlight.js/lib/languages/powershell";
import plaintext from "highlight.js/lib/languages/plaintext";
import type { HLJSApi, Language } from "highlight.js";

function vex(hl: HLJSApi): Language {
  return {
    name: "VEX",
    aliases: ["vfl", "wrangle"],
    keywords: {
      keyword:
        "if else for foreach while do return break continue struct function export const import " +
        "illuminance gather forpoints",
      type: "float int vector vector2 vector4 matrix matrix2 matrix3 string void dict bsdf",
      built_in:
        "ch chf chi chs chv chramp chp point prim vertex detail setpointattrib setprimattrib " +
        "setdetailattrib addpoint addprim addvertex removepoint removeprim nearpoint nearpoints " +
        "pcopen pcfilter pcfind xyzdist primuv volumesample fit fit01 clamp lerp smooth noise " +
        "snoise onoise anoise curlnoise rand random length normalize cross dot abs min max pow " +
        "sin cos tan floor ceil frac rint sqrt npoints nprims printf sprintf len append push " +
        "resize ident maketransform rotate scale translate set getbbox relbbox",
      literal: "PI E",
    },
    contains: [
      hl.C_LINE_COMMENT_MODE,
      hl.C_BLOCK_COMMENT_MODE,
      hl.QUOTE_STRING_MODE,
      hl.APOS_STRING_MODE,
      { className: "variable", begin: /\b[fvisp234u]?(?:\[\])?@[A-Za-z_]\w*/ },
      { className: "variable", begin: /(?<![\w.])@[A-Za-z_]\w*/ },
      hl.C_NUMBER_MODE,
      { className: "meta", begin: /#\s*(?:include|define|pragma|ifdef|ifndef|endif)\b/, end: /$/ },
      { className: "title.function", begin: /\b[A-Za-z_]\w*(?=\s*\()/, relevance: 0 },
    ],
  };
}

hljs.registerLanguage("c", c);
hljs.registerLanguage("python", python);
hljs.registerLanguage("json", json);
hljs.registerLanguage("bash", bash);
hljs.registerLanguage("powershell", powershell);
hljs.registerLanguage("plaintext", plaintext);
hljs.registerLanguage("vex", vex);

const ALIAS: Record<string, string> = {
  vex: "vex", vfl: "vex", wrangle: "vex", c: "c", "c++": "c", cpp: "c", glsl: "c", opencl: "c", hlsl: "c",
  python: "python", py: "python", py3: "python", python3: "python", hou: "python",
  json: "json", jsonc: "json",
  bash: "bash", sh: "bash", shell: "bash", zsh: "bash", console: "bash",
  powershell: "powershell", ps1: "powershell", ps: "powershell", pwsh: "powershell", bat: "powershell", cmd: "powershell",
};

/** 规范化语言名；未知语言（含 usd / hscript）返回 "plaintext" */
export function normLang(lang: string | undefined): string {
  const k = (lang || "").trim().toLowerCase();
  return ALIAS[k] || "plaintext";
}

const cache = new Map<string, string>();

/** 返回高亮后的 HTML（已转义）。按 (lang, code) 缓存，流式时只有尾部代码块会重算。 */
export function highlight(code: string, lang: string | undefined): string {
  const l = normLang(lang);
  const key = l + "\u0000" + code;
  const hit = cache.get(key);
  if (hit !== undefined) return hit;
  let out: string;
  try {
    out = l === "plaintext" ? escapeHtml(code) : hljs.highlight(code, { language: l, ignoreIllegals: true }).value;
  } catch {
    out = escapeHtml(code);
  }
  if (cache.size > 400) cache.clear();
  cache.set(key, out);
  return out;
}

export function escapeHtml(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
