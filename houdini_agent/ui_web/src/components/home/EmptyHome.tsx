// 空会话首页（Claude 式）：按时段问候（衬线大字）、居中输入框、起手式分类 chips。
// 点 chip 展开该类起手式；点一条 → insertTemplate(body)（后端发 prefillComposer 填进输入框，不直接发送）。
import { useMemo, useState } from "react";
import { ArrowRight, Box, Building2, Flame, Layers, Mountain, Sparkles, Sun, Wand2, X } from "lucide-react";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { cx } from "../ui";
import { Composer } from "../composer/Composer";
import { act, openDialog, useQuery } from "../sidebar/rpc";
import "./home.css";

interface Tpl { ty?: string; cat?: string; t: string; body: string; note?: string; scratch?: boolean }

const plain = (b: string) => String(b || "").replace(/\{\{([^:}]+):?([^}]*)\}\}/g, (_m, n, d) => d || n);
const parse = (r: any): Tpl[] => {
  try {
    const v = typeof r === "string" ? JSON.parse(r) : r;
    return Array.isArray(v) ? v : [];
  } catch {
    return [];
  }
};

function greeting(lang: "zh" | "en") {
  const h = new Date().getHours();
  if (h < 5) return t(lang, "夜深了", "Working late");
  if (h < 11) return t(lang, "早上好", "Good morning");
  if (h < 13) return t(lang, "中午好", "Good afternoon");
  if (h < 18) return t(lang, "下午好", "Good afternoon");
  return t(lang, "晚上好", "Good evening");
}

const CAT_ICONS: [RegExp, typeof Box][] = [
  [/建模|model/i, Box], [/布局|layout|scatter/i, Layers], [/地形|terrain/i, Mountain], [/特效|fx|sim/i, Flame],
  [/渲染|render|light/i, Sun], [/建筑|build/i, Building2],
];
const catIcon = (c: string) => (CAT_ICONS.find(([re]) => re.test(c))?.[1]) || Wand2;

export function EmptyHome() {
  const lang = useLang();
  const connected = !!useCtl<boolean>("houdiniConnected");
  const instLabel = useCtl<string>("activeInstanceLabel") || "";
  const [meshy] = useQuery<Tpl[]>("starterMeshy", [], { initial: [], deps: [lang], map: parse });
  const [hou] = useQuery<Tpl[]>("starterHou", [], { initial: [], deps: [lang], map: parse });
  const [cat, setCat] = useState<string | null>(null);

  const cats = useMemo(() => {
    const out: { key: string; label: string; icon: typeof Box; items: Tpl[]; meshy?: boolean }[] = [];
    if (meshy.length) out.push({ key: "__meshy", label: t(lang, "Meshy 3D 生成", "Meshy 3D"), icon: Sparkles, items: meshy, meshy: true });
    const byCat = new Map<string, Tpl[]>();
    hou.forEach((h) => {
      const c = h.cat || t(lang, "其它", "Other");
      byCat.set(c, [...(byCat.get(c) || []), h]);
    });
    byCat.forEach((items, c) => out.push({ key: c, label: c, icon: catIcon(c), items }));
    return out;
  }, [meshy, hou, lang]);
  const open = cats.find((c) => c.key === cat) || null;

  return (
    <div className="home">
      <div className="home-inner">
        <h1 className="home-greet">
          <HouGlyph />
          <span>{greeting(lang)}</span>
        </h1>
        <p className="home-sub">
          {connected && instLabel
            ? <>{t(lang, "已连接", "Connected to")} <span className="home-inst">{instLabel}</span> · {t(lang, "想在场景里做点什么？", "what shall we build?")}</>
            : t(lang, "想在 Houdini 里做点什么？", "What shall we build in Houdini?")}
        </p>

        <Composer variant="home" autoFocus />

        <div className="home-chips">
          {cats.map((c) => {
            const Icon = c.icon;
            return (
              <button key={c.key} className={cx("home-chip", c.meshy && "is-meshy", cat === c.key && "is-on")}
                onClick={() => setCat((k) => (k === c.key ? null : c.key))}>
                <Icon />
                <span>{c.label}</span>
              </button>
            );
          })}
          <button className="home-chip is-ghost" onClick={() => openDialog("templates")}>
            <span>{t(lang, "全部模板", "All templates")}</span>
            <ArrowRight />
          </button>
        </div>

        {open && (
          <div className="home-list">
            <div className="home-list-head">
              <span>{open.label}</span>
              <button className="home-list-x" aria-label={t(lang, "收起", "Close")} onClick={() => setCat(null)}><X /></button>
            </div>
            {open.items.map((it, i) => (
              <button key={i} className="home-item" onClick={() => {
                setCat(null);
                act("insertTemplate", it.body);
              }}>
                <span className="home-item-title">
                  {it.ty && <span className="home-item-ty">{it.ty}</span>}
                  {it.t}
                </span>
                <span className="home-item-body">{plain(it.body)}</span>
                {it.note && <span className="home-item-note">{it.note}</span>}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

/** 本项目自绘的小标识：三个相连的节点（程序化网络的意象） */
function HouGlyph() {
  return (
    <svg className="home-glyph" viewBox="0 0 32 32" aria-hidden>
      <path d="M9 9 L23 9 M9 9 L16 23 M23 9 L16 23" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" opacity="0.55" />
      <circle cx="9" cy="9" r="4" fill="currentColor" />
      <circle cx="23" cy="9" r="4" fill="currentColor" />
      <circle cx="16" cy="23" r="4" fill="currentColor" />
    </svg>
  );
}
