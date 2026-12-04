// 应用内帮助中心（帮助 → 使用说明 / F1）：左侧主题导航；首页搜索 + 主题卡片；主题页文章列表；文章页正文。
// 文章随应用打包（houdini_agent/help），离线可用；数据由后端 helpData 一次给全（主题、文章标题、摘要、正文）。
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  ArrowLeft, Box, Brain, ChevronRight, Clock, Cpu, Keyboard, LifeBuoy, MessageSquare, Puzzle, Rocket, Search,
  Shield, SlidersHorizontal, Wrench, X,
} from "lucide-react";
import { t, useLang } from "../../hooks";
import { Button, IconButton } from "../ui";
import { rpc, useModalLayer } from "../dialogs/rpc";
import { act, openDialog } from "../sidebar/rpc";
import "../markdown/markdown.css";
import "./help.css";

interface Article { id: string; title: string; summary: string; body: string }
interface Topic { id: string; icon: string; title: string; desc: string; articles: Article[] }

const ICONS: Record<string, ReactNode> = {
  rocket: <Rocket />, message: <MessageSquare />, cpu: <Cpu />, sliders: <SlidersHorizontal />, box: <Box />,
  brain: <Brain />, puzzle: <Puzzle />, clock: <Clock />, wrench: <Wrench />, shield: <Shield />, keyboard: <Keyboard />,
};

type View = { kind: "home" } | { kind: "topic"; id: string } | { kind: "article"; id: string } | { kind: "search"; q: string };

/** 搜索：标题命中优先，其次摘要 / 正文；返回带上下文片段的结果 */
function searchArticles(topics: Topic[], q: string) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const out: { a: Article; topic: Topic; score: number; snip: string }[] = [];
  for (const topic of topics) {
    for (const a of topic.articles) {
      const title = a.title.toLowerCase();
      const body = a.body.toLowerCase();
      if (!words.every((w) => title.includes(w) || body.includes(w) || topic.title.toLowerCase().includes(w))) continue;
      const score = words.reduce((s, w) => s + (title.includes(w) ? 10 : 0) + (body.split(w).length - 1), 0);
      const at = body.indexOf(words[0]);
      const plain = a.body.replace(/[#*`>|]/g, "").replace(/\]\([^)]*\)/g, "]").replace(/\[|\]/g, "");
      const pi = at < 0 ? -1 : plain.toLowerCase().indexOf(words[0]);
      const snip = pi < 0 ? a.summary : (pi > 30 ? "…" : "") + plain.slice(Math.max(0, pi - 30), pi + 90).replace(/\s+/g, " ") + "…";
      out.push({ a, topic, score, snip });
    }
  }
  return out.sort((x, y) => y.score - x.score);
}

export function HelpCenter({ open, article, onClose }: { open: boolean; article?: string; onClose: () => void }) {
  const lang = useLang();
  const [topics, setTopics] = useState<Topic[] | null>(null);
  const [err, setErr] = useState("");
  const [view, setView] = useState<View>({ kind: "home" });
  const [hist, setHist] = useState<View[]>([]);
  const [q, setQ] = useState("");
  const mainRef = useRef<HTMLDivElement>(null);
  const isTop = useModalLayer(open);

  useEffect(() => {
    if (!open) return;
    rpc<string>("helpData").then((s) => {
      const d = JSON.parse(s || "{}");
      setTopics(d.topics || []);
      setErr(d.error || "");
    }).catch((e) => { setTopics([]); setErr(String(e)); });
  }, [open, lang]);

  useEffect(() => {
    if (!open) return;
    setHist([]);
    setQ("");
    setView(article?.startsWith("topic:") ? { kind: "topic", id: article.slice(6) } : article ? { kind: "article", id: article } : { kind: "home" });
  }, [open, article]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && isTop()) { e.stopPropagation(); onClose(); } };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [open, onClose, isTop]);

  useEffect(() => { mainRef.current?.scrollTo({ top: 0 }); }, [view]);

  const byId = useMemo(() => {
    const m = new Map<string, { a: Article; topic: Topic }>();
    for (const topic of topics || []) for (const a of topic.articles) m.set(a.id, { a, topic });
    return m;
  }, [topics]);

  if (!open) return null;

  const go = (v: View) => { setHist((h) => [...h, view]); setView(v); };
  const back = () => { setHist((h) => { const p = h[h.length - 1]; if (p) setView(p); return h.slice(0, -1); }); };
  const doSearch = (s: string) => { setQ(s); if (s.trim()) setView({ kind: "search", q: s.trim() }); else setView({ kind: "home" }); };
  const curTopic = view.kind === "topic" ? view.id : view.kind === "article" ? byId.get(view.id)?.topic.id : "";

  const mdComponents: Components = {
    a({ href, children }) {
      const h = href || "";
      if (h.startsWith("help:")) {
        const id = h.slice(5);
        return <a href="#" className="hc-link" onClick={(e) => { e.preventDefault(); if (byId.has(id)) go({ kind: "article", id }); }}>{children}</a>;
      }
      return <a href={h} onClick={(e) => { e.preventDefault(); act("openExternalUrl", h); }}>{children}</a>;
    },
  };

  const searchBox = (big?: boolean) => (
    <label className={big ? "hc-search is-big" : "hc-search"}>
      <Search size={15} />
      <input value={q} placeholder={t(lang, "搜索帮助文章…", "Search help articles…")} autoFocus={big}
        onChange={(e) => doSearch(e.target.value)} />
      {q && <IconButton size="sm" icon={<X />} label={t(lang, "清除", "Clear")} onClick={() => doSearch("")} />}
    </label>
  );

  const articleRow = (a: Article, sub?: ReactNode) => (
    <button key={a.id} className="hc-row" onClick={() => go({ kind: "article", id: a.id })}>
      <span className="hc-row-main">
        <span className="hc-row-title">{a.title}</span>
        <span className="hc-row-sub">{sub ?? a.summary}</span>
      </span>
      <ChevronRight size={15} />
    </button>
  );

  let body: ReactNode = null;
  if (topics === null) body = <div className="hc-empty">{t(lang, "正在载入…", "Loading…")}</div>;
  else if (!topics.length) body = <div className="hc-empty">{t(lang, "帮助文章载入失败：", "Couldn't load help articles: ")}{err || "—"}</div>;
  else if (view.kind === "home") {
    body = (
      <div className="hc-home">
        <h1>{t(lang, "搜索答案或按主题浏览", "Search for answers or browse by topic")}</h1>
        {searchBox(true)}
        <div className="hc-grid">
          {topics.map((tp) => (
            <button key={tp.id} className="hc-card" onClick={() => go({ kind: "topic", id: tp.id })}>
              <span className="hc-card-icon">{ICONS[tp.icon] || <LifeBuoy />}</span>
              <span className="hc-card-title">{tp.title}</span>
              <span className="hc-card-desc">{tp.desc}</span>
              <span className="hc-card-count">{tp.articles.length} {t(lang, "篇文章", tp.articles.length === 1 ? "article" : "articles")}</span>
            </button>
          ))}
        </div>
      </div>
    );
  } else if (view.kind === "topic") {
    const tp = topics.find((x) => x.id === view.id);
    body = tp ? (
      <div className="hc-page">
        <div className="hc-crumbs"><a href="#" onClick={(e) => { e.preventDefault(); setView({ kind: "home" }); }}>{t(lang, "帮助中心", "Help center")}</a> / {tp.title}</div>
        <h1>{tp.title}</h1>
        <p className="hc-lead">{tp.desc}</p>
        <div className="hc-list">{tp.articles.map((a) => articleRow(a))}</div>
      </div>
    ) : null;
  } else if (view.kind === "search") {
    const res = searchArticles(topics, view.q);
    body = (
      <div className="hc-page">
        {searchBox()}
        <div className="hc-crumbs hc-gap">{t(lang, `“${view.q}” 共 ${res.length} 条结果`, `${res.length} result${res.length === 1 ? "" : "s"} for “${view.q}”`)}</div>
        {res.length ? <div className="hc-list">{res.map((r) => articleRow(r.a, <><b>{r.topic.title}</b> · {r.snip}</>))}</div>
          : <div className="hc-empty">{t(lang, "没有找到相关文章。换个说法试试，或者给我们发送反馈。", "No matching articles. Try other words, or send us feedback.")}</div>}
      </div>
    );
  } else {
    const hit = byId.get(view.id);
    if (!hit) body = <div className="hc-empty">{t(lang, "找不到这篇文章。", "Article not found.")}</div>;
    else {
      const arts = hit.topic.articles;
      const i = arts.findIndex((a) => a.id === hit.a.id);
      body = (
        <article className="hc-page">
          <div className="hc-crumbs">
            <a href="#" onClick={(e) => { e.preventDefault(); setView({ kind: "home" }); }}>{t(lang, "帮助中心", "Help center")}</a>
            {" / "}
            <a href="#" onClick={(e) => { e.preventDefault(); go({ kind: "topic", id: hit.topic.id }); }}>{hit.topic.title}</a>
          </div>
          <h1>{hit.a.title}</h1>
          <div className="md md-prose hc-md">
            <ReactMarkdown remarkPlugins={[remarkGfm]} components={mdComponents} urlTransform={(u) => u}>{hit.a.body}</ReactMarkdown>
          </div>
          <div className="hc-pager">
            {i > 0 ? <button className="hc-pg" onClick={() => go({ kind: "article", id: arts[i - 1].id })}><span>{t(lang, "上一篇", "Previous")}</span>{arts[i - 1].title}</button> : <span />}
            {i < arts.length - 1 ? <button className="hc-pg is-next" onClick={() => go({ kind: "article", id: arts[i + 1].id })}><span>{t(lang, "下一篇", "Next")}</span>{arts[i + 1].title}</button> : <span />}
          </div>
          <div className="hc-foot">
            <span>{t(lang, "没解决你的问题？", "Didn't solve your problem?")}</span>
            <Button size="sm" variant="secondary" onClick={() => openDialog("feedback")}>{t(lang, "发送反馈", "Send feedback")}</Button>
          </div>
        </article>
      );
    }
  }

  return (
    <div className="hc-overlay" role="dialog" aria-label={t(lang, "帮助中心", "Help center")}>
      <div className="hc-shell">
        <header className="hc-top">
          {hist.length > 0 && <IconButton size="sm" icon={<ArrowLeft />} label={t(lang, "后退", "Back")} onClick={back} />}
          <button className="hc-brand" onClick={() => { setQ(""); setView({ kind: "home" }); }}><LifeBuoy size={16} />{t(lang, "Houdini Agent 帮助中心", "Houdini Agent Help Center")}</button>
          <span className="hc-spacer" />
          {view.kind !== "home" && view.kind !== "search" && searchBox()}
          <IconButton size="sm" icon={<X />} label={t(lang, "关闭", "Close")} onClick={onClose} />
        </header>
        <div className="hc-body">
          <nav className="hc-nav">
            {(topics || []).map((tp) => (
              <button key={tp.id} className={tp.id === curTopic ? "hc-nav-item is-on" : "hc-nav-item"} onClick={() => go({ kind: "topic", id: tp.id })}>
                {ICONS[tp.icon] || <LifeBuoy />}<span>{tp.title}</span><ChevronRight size={13} />
              </button>
            ))}
          </nav>
          <div className="hc-main" ref={mainRef}>{body}</div>
        </div>
      </div>
    </div>
  );
}
