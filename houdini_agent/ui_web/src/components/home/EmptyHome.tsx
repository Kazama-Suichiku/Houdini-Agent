// 空会话首页（Claude 式）：按时段问候（衬线大字）、居中输入框、起手式分类 chips。
// 点 chip 展开该类起手式；点一条 → insertStarter(body)（后端发 prefillComposer 填进输入框，不直接发送）。
// 没连上软件时在输入框下列出开着的软件和「打开」按钮；第一次打开先问主要用哪些软件（appsOnboarded / chooseApps）。
import { useMemo, useState } from "react";
import { Box, Building2, Flame, Layers, Mountain, Sparkles, Sun, Wand2, X } from "lucide-react";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { BrandMark, Button, cx } from "../ui";
import { AppItem, OpenAppButton } from "../settings/PagesManage";
import { rpc, useRpc } from "../dialogs/rpc";
import { Composer } from "../composer/Composer";
import { act, useQuery } from "../sidebar/rpc";
import "./home.css";

interface Tpl { ty?: string; cat?: string; t: string; body: string; note?: string }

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
  const apps = (useCtl<{ id: string; name: string; label: string }[]>("connectedApps") || []).filter(Boolean);
  const [meshy] = useQuery<Tpl[]>("starterMeshy", [], { initial: [], deps: [lang], map: parse });
  const { data: appItems } = useRpc<AppItem[]>("appItems", [], [], { signals: ["managementChanged", "appsChanged"] });
  const { data: onboarded, reload: reloadOnboarded } = useRpc<boolean>("appsOnboarded", [], true);
  const enabled = appItems.filter((a) => a.enabled);
  const houOn = enabled.some((a) => a.id === "houdini");
  const [hou] = useQuery<Tpl[]>("starterHou", [], { initial: [], deps: [lang, houOn], map: parse });
  const [cat, setCat] = useState<string | null>(null);
  const notOpen = enabled.filter((a) => a.status !== "connected");
  const names = enabled.map((a) => a.name);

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
          <BrandMark size={34} className="home-glyph" />
          <span>{greeting(lang)}</span>
        </h1>
        <p className="home-sub">
          {apps.length
            ? <>{t(lang, "已连接", "Connected to")}{" "}
                {apps.map((a, i) => <span key={a.id}>{i > 0 && " · "}<span className="home-inst">{a.label || a.name}</span></span>)}
                {" · "}{t(lang, "想做点什么？", "what shall we build?")}</>
            : names.length
              ? t(lang, `想做点什么？可以直接聊，要动手时我会打开 ${names.join(" 或 ")}。`,
                  `What shall we build? Just ask; I'll open ${names.join(" or ")} when the work needs it.`)
              : t(lang, "想做点什么？", "What shall we build?")}
        </p>

        <Composer variant="home" autoFocus />

        {!onboarded && appItems.length > 0
          ? <AppChooser items={appItems} onDone={reloadOnboarded} />
          : notOpen.length > 0 && apps.length === 0 && (
            <div className="home-apps">
              {notOpen.map((a) => (
                <span key={a.id} className="home-app">
                  <span className={cx("home-app-dot", "is-" + a.status)} />
                  <span className="home-app-name">{a.name}</span>
                  <span className="home-app-state">{a.status === "running" ? t(lang, "已打开，未连接", "open, not connected") : t(lang, "未打开", "not open")}</span>
                  {a.status !== "running" && <OpenAppButton app={a} variant="ghost" />}
                </span>
              ))}
            </div>
          )}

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
                act("insertStarter", it.body);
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

/** 第一次打开：选主要用的软件。没选的关掉（侧栏「插件」页随时能改）。 */
function AppChooser({ items, onDone }: { items: AppItem[]; onDone: () => void }) {
  const lang = useLang();
  const [picked, setPicked] = useState<Set<string>>(() => new Set(items.filter((a) => a.enabled).map((a) => a.id)));
  const toggle = (id: string) => setPicked((p) => {
    const n = new Set(p);
    if (n.has(id)) n.delete(id); else n.add(id);
    return n;
  });
  return (
    <div className="home-choose">
      <div className="home-choose-q">{t(lang, "你主要用哪些软件？", "Which apps do you work in?")}</div>
      <div className="home-choose-sub">
        {t(lang, "Agent 只会操作你选的软件。不选也能直接聊天、处理文件、生成 3D 模型。以后在侧栏「插件」里能改。",
          "The agent only works in the apps you pick. With none picked you can still chat, work with files and generate 3D models. Change this later under Plugins in the sidebar.")}
      </div>
      <div className="home-choose-opts">
        {items.map((a) => (
          <button key={a.id} className={cx("home-choose-opt", picked.has(a.id) && "is-on")} aria-pressed={picked.has(a.id)}
            onClick={() => toggle(a.id)}>
            <span className="home-choose-check" />
            <span className="home-choose-name">{a.name}</span>
            <span className="home-choose-desc">{a.description}</span>
          </button>
        ))}
      </div>
      <div className="home-choose-foot">
        <Button variant="primary" size="sm" onClick={() => rpc("chooseApps", [...picked]).then(onDone)}>
          {picked.size ? t(lang, "完成", "Done") : t(lang, "都不用，直接开始", "None, just start")}
        </Button>
      </div>
    </div>
  );
}
