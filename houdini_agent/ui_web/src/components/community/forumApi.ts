// 「社区」面板（帖子）的数据层：调 Controller.communityForum(rid, op, args)，结果从 communityForumResult 信号按 rid 取回。
// 网络请求在 Python 子线程里做（ui/mixins/community_forum_mixin.py），界面不会卡。
// 另含：站内相对地址补全、服务端已过滤的 html 再按白名单清一遍（只留排版标签，图片只认本站上传的）。
import { create } from "zustand";
import { onEvent } from "../../bridge";
import { rpc } from "../dialogs/rpc";
import type { CommunityUser } from "./account";

export interface Author { id: number | null; name: string; avatar: string }
export interface Media { id: string; kind: "image" | "file"; name: string; size: number; url?: string; downloads?: number }
export interface Thread {
  id: number; category: string; category_name: string; title: string; tags: string[]; excerpt: string;
  author: Author; status: string; pinned: boolean; featured: boolean; locked: boolean; solved: boolean;
  solved_reply_id: number | null; reply_count: number; like_count: number; view_count: number;
  created_at: number; edited_at: number | null; last_reply_at: number; last_reply_user: Author | null;
  post: { id: string; title: string } | null; url: string;
  liked?: boolean; following?: boolean; can_edit?: boolean;
  body?: string; html?: string; attachments?: Media[];
}
export interface Reply {
  id: number; thread_id: number; floor: number; status: string; author: Author | null; body: string; html: string;
  like_count: number; created_at: number; edited_at: number | null; solved: boolean;
  quote: { id: number; floor: number; author: Author | null; excerpt: string } | null;
  liked?: boolean; can_edit?: boolean;
  thread?: { id: number; title: string }; excerpt?: string;
}
export interface Note {
  id: number; kind: "reply" | "follow" | "quote" | "mention" | "solved" | "removed"; actor: Author | null; note: string;
  read: boolean; created_at: number; thread: { id: number; title: string; status: string } | null;
  reply_id: number | null; floor: number | null; url: string;
}
export interface Profile {
  user: { id: number; name: string; avatar: string; bio: string; github: string; created_at: number; is_admin: boolean };
  stats: { threads: number; replies: number; posts: number; likes: number };
}
export interface ThreadPage { items: Thread[]; total: number; page: number; per: number }
export interface ReplyPage { items: Reply[]; total: number; page: number; per: number; solved: Reply | null }

export class ForumError extends Error {
  code: string;
  constructor(message: string, code = "") {
    super(message);
    this.code = code;
  }
}

type Pending = { resolve: (v: any) => void; reject: (e: ForumError) => void };
const pending = new Map<string, Pending>();
let hooked = false;
let seq = 0;

function hook() {
  if (hooked) return;
  hooked = true;
  onEvent((ev) => {
    if (ev.kind !== "signal" || (ev.data as any).name !== "communityForumResult") return;
    let r: any;
    try {
      r = JSON.parse(String(((ev.data as any).args || [])[0]));
    } catch {
      return;
    }
    const p = pending.get(String(r?.rid));
    if (!p) return;
    pending.delete(String(r.rid));
    if (r.ok) p.resolve(r.data);
    else p.reject(new ForumError(String(r.error || "社区服务出错"), String(r.code || "")));
  });
}

function track<T>(send: (rid: string) => Promise<unknown>): Promise<T> {
  hook();
  const rid = `f${Date.now().toString(36)}${++seq}`;
  return new Promise<T>((resolve, reject) => {
    pending.set(rid, { resolve, reject });
    send(rid).catch((e) => {
      pending.delete(rid);
      reject(new ForumError(String(e?.message || e)));
    });
  });
}

/** 调一个社区操作（op 见 community_forum_mixin._OPS）。失败抛 ForumError（message 可直接给用户看）。 */
export function forum<T = any>(op: string, args: Record<string, unknown> = {}): Promise<T> {
  return track<T>((rid) => rpc("communityForum", rid, op, JSON.stringify(args)));
}

/** 剪贴板图片 → 上传（结果同 forum("upload")） */
export function forumPasteImage(): Promise<{ media: Media; quota: unknown }> {
  return track((rid) => rpc("communityForumPasteImage", rid));
}

/* ---------------- 未读通知（侧栏红点） ---------------- */

interface UnreadState { unread: number; set: (n: number) => void }
export const useForumUnread = create<UnreadState>((set) => ({ unread: 0, set: (unread) => set({ unread }) }));

export function refreshUnread(): Promise<void> {
  return forum<{ unread: number }>("unread").then((d) => useForumUnread.getState().set(Number(d?.unread) || 0),
    () => undefined);
}

/* ---------------- 面板内导航 ---------------- */

export type ForumScreen =
  | { name: "list" }
  | { name: "thread"; id: number; replyId?: number; floor?: number }
  | { name: "compose"; edit?: Thread }
  | { name: "notes" }
  | { name: "user"; id: number };

interface NavState {
  stack: ForumScreen[];
  go: (s: ForumScreen) => void;
  back: () => void;
  home: () => void;
}
export const useForumNav = create<NavState>((set) => ({
  stack: [{ name: "list" }],
  go: (s) => set((st) => ({ stack: [...st.stack, s].slice(-20) })),
  back: () => set((st) => ({ stack: st.stack.length > 1 ? st.stack.slice(0, -1) : st.stack })),
  home: () => set({ stack: [{ name: "list" }] }),
}));

/* ---------------- 地址 ---------------- */

/** 服务器给的本站相对地址（/api/community/…、/community/…）补上站点地址 */
export function absUrl(site: string, u: string | undefined | null): string {
  const s = String(u || "");
  return s.startsWith("/") && !s.startsWith("//") ? site.replace(/\/+$/, "") + s : s;
}

export function withAvatar<T extends { avatar?: string } | null | undefined>(site: string, a: T): T {
  return a && a.avatar ? { ...a, avatar: absUrl(site, a.avatar) } : a;
}

export const asUser = (site: string, a: Author | null | undefined): CommunityUser =>
  ({ id: a?.id ?? undefined, name: a?.name || "?", avatar: a?.avatar ? absUrl(site, a.avatar) : "" });

export const threadWebUrl = (site: string, id: number, replyId?: number | null) =>
  `${site}/community/thread.html?id=${id}${replyId ? `#r${replyId}` : ""}`;
export const userWebUrl = (site: string, id: number) => `${site}/community/user.html?id=${id}`;

/* ---------------- html 白名单 ---------------- */

const TAGS = new Set(["p", "br", "strong", "b", "em", "i", "del", "s", "code", "pre", "blockquote", "ul", "ol", "li", "a",
  "img", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "table", "thead", "tbody", "tr", "th", "td", "span", "sup", "sub"]);
const DROP = new Set(["script", "style", "iframe", "object", "embed", "form", "input", "textarea", "button", "select",
  "svg", "math", "link", "meta", "video", "audio", "frame", "frameset", "noscript", "template"]);
const ATTRS: Record<string, string[]> = { a: ["href", "title"], img: ["src", "alt", "title", "width", "height"],
  th: ["align"], td: ["align"], ol: ["start"], code: ["class"], span: ["class"] };

/**
 * 帖子 / 回复的 html（服务端已渲染并过滤）在 App 里再按白名单清一遍：
 * 未知标签只留文字；链接只留 http(s) / mailto / 本站相对地址；图片只显示本站上传的（/api/community/media/…）。
 * 相对地址补成 site 开头的绝对地址。
 */
export function cleanHtml(html: string, site: string): string {
  const doc = new DOMParser().parseFromString(`<div>${html || ""}</div>`, "text/html");
  const root = doc.body.firstElementChild as HTMLElement | null;
  if (!root) return "";
  const walk = (el: Element) => {
    for (const ch of Array.from(el.childNodes)) {
      if (ch.nodeType === Node.COMMENT_NODE) {
        ch.remove();
        continue;
      }
      if (ch.nodeType !== Node.ELEMENT_NODE) continue;
      const e = ch as Element;
      const tag = e.tagName.toLowerCase();
      if (DROP.has(tag)) {
        e.remove();
        continue;
      }
      walk(e);
      if (!TAGS.has(tag)) {
        e.replaceWith(...Array.from(e.childNodes));
        continue;
      }
      const mention = tag === "a" && /\bmention\b/.test(e.getAttribute("class") || "");
      const keep = ATTRS[tag] || [];
      for (const a of Array.from(e.attributes)) if (!keep.includes(a.name)) e.removeAttribute(a.name);
      if (tag === "a") {
        const h = (e.getAttribute("href") || "").trim();
        if (/^(https?:|mailto:)/i.test(h)) e.setAttribute("href", h);
        else if (h.startsWith("/") && !h.startsWith("//")) e.setAttribute("href", absUrl(site, h));
        else e.removeAttribute("href");
        e.setAttribute("class", mention ? "md-link fm-mention" : "md-link");
      } else if (tag === "img") {
        const s = (e.getAttribute("src") || "").trim();
        if (s.startsWith("/api/community/media/")) e.setAttribute("src", absUrl(site, s));
        else if (/^data:image\/(png|jpeg|gif|webp|svg\+xml)[;,]/i.test(s)) e.setAttribute("src", s);
        else if (s.startsWith(site + "/api/community/media/")) e.setAttribute("src", s);
        else {
          e.replaceWith(doc.createTextNode(e.getAttribute("alt") || ""));
          continue;
        }
        e.setAttribute("loading", "lazy");
        e.setAttribute("referrerpolicy", "no-referrer");
      } else if (tag === "code" || tag === "span") {
        const c = (e.getAttribute("class") || "").split(/\s+/).filter((x) => /^(language-[\w+-]+|mention)$/.test(x));
        if (c.length) e.setAttribute("class", c.join(" "));
        else e.removeAttribute("class");
      }
    }
  };
  walk(root);
  return root.innerHTML;
}

/** 站内帖子 / 个人主页链接 → 面板里打开；其它 → null（交给系统浏览器） */
export function inAppTarget(href: string, site: string): ForumScreen | null {
  let u: URL;
  try {
    u = new URL(href, site || "https://houdini-agent.com");
  } catch {
    return null;
  }
  const base = (() => {
    try {
      return new URL(site).host;
    } catch {
      return "";
    }
  })();
  if (base && u.host !== base) return null;
  const id = Number(u.searchParams.get("id"));
  if (!id) return null;
  if (u.pathname === "/community/thread.html") {
    const m = /^#r(\d+)$/.exec(u.hash);
    return { name: "thread", id, replyId: m ? Number(m[1]) : undefined };
  }
  if (u.pathname === "/community/user.html") return { name: "user", id };
  return null;
}

/* ---------------- 显示 ---------------- */

export const CATS: { id: string; zh: string; en: string; admin?: boolean }[] = [
  { id: "question", zh: "提问求助", en: "Questions" },
  { id: "share", zh: "分享与教程", en: "Share & tutorials" },
  { id: "works", zh: "作品讨论", en: "Works" },
  { id: "feedback", zh: "建议与反馈", en: "Feedback" },
  { id: "announce", zh: "公告", en: "Announcements", admin: true },
];
export const catName = (id: string, L: "zh" | "en") => {
  const c = CATS.find((x) => x.id === id);
  return c ? (L === "en" ? c.en : c.zh) : id;
};

export function relTime(ts: number | null | undefined, L: "zh" | "en"): string {
  if (!ts) return "";
  const d = Math.max(0, Date.now() / 1000 - ts);
  const zh = L === "zh";
  if (d < 60) return zh ? "刚刚" : "just now";
  if (d < 3600) return zh ? `${Math.floor(d / 60)} 分钟前` : `${Math.floor(d / 60)}m ago`;
  if (d < 86400) return zh ? `${Math.floor(d / 3600)} 小时前` : `${Math.floor(d / 3600)}h ago`;
  const days = Math.floor(d / 86400);
  if (days < 30) return zh ? `${days} 天前` : `${days}d ago`;
  return new Date(ts * 1000).toLocaleDateString(zh ? "zh-CN" : "en-US", { year: "numeric", month: "short", day: "numeric" });
}
