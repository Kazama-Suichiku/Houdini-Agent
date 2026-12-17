// 「社区」主区整页（侧栏「社区」进入）：帖子列表 / 帖子详情 / 发帖与编辑 / 通知 / 个人主页。
// 数据走 forumApi（Controller.communityForum，子线程联网）；浏览不需要登录，发帖、回复、点赞、通知需要登录。
import { useEffect, useState, type ReactNode } from "react";
import { Bell, ExternalLink, Eye, Heart, MessageSquare, PanelLeft, Paperclip, Pencil, Plus, Search, X } from "lucide-react";
import { create } from "zustand";
import { useApp } from "../../store";
import { t, useLang } from "../../hooks";
import { Button, IconButton, Spinner, cx, pushToast } from "../ui";
import { Empty, Segmented, TextInput, TextArea } from "../dialogs/kit";
import { CommunityAvatar, useCommunityAccount, type CommunityAccount } from "./account";
import { fmtSize } from "./PublishCard";
import { ForumEditor, ForumErr } from "./ForumEditor";
import { ThreadView } from "./ForumThread";
import { Back, LoginBox, ThreadFlags, openUrl, useSite } from "./forumParts";
import {
  CATS, ForumError, asUser, catName, forum, refreshUnread, relTime, threadWebUrl, useForumNav,
  useForumUnread, userWebUrl, type ForumScreen, type Media, type Note, type Profile, type Reply, type Thread, type ThreadPage,
} from "./forumApi";
import "./community.css";
import "./forum.css";

type Lang = "zh" | "en";

/* ---------------- 页面 ---------------- */

function webUrl(site: string, s: ForumScreen): string {
  switch (s.name) {
    case "thread": return threadWebUrl(site, s.id, s.replyId);
    case "user": return userWebUrl(site, s.id);
    case "compose": return s.edit ? threadWebUrl(site, s.edit.id) : `${site}/community/compose.html`;
    case "notes": return `${site}/community/notifications.html`;
    default: return `${site}/community/`;
  }
}

export function ForumPage({ sidebarOpen, onToggleSidebar }: { sidebarOpen: boolean; onToggleSidebar: () => void }) {
  const L = useLang();
  const hasWindow = useApp((s) => !!s.win);
  const acct = useCommunityAccount();
  const site = useSite(acct);
  const stack = useForumNav((s) => s.stack);
  const go = useForumNav((s) => s.go);
  const screen = stack[stack.length - 1];
  const unread = useForumUnread((s) => s.unread);
  useEffect(() => {
    if (acct.loggedIn) refreshUnread();
  }, [acct.loggedIn]);
  const key = JSON.stringify({ n: screen.name, id: (screen as any).id, e: (screen as any).edit?.id, d: stack.length });

  return (
    <div className="pg fm">
      <div className="pg-topbar">
        {!sidebarOpen && !hasWindow && (
          <IconButton icon={<PanelLeft />} label={t(L, "展开侧栏", "Open sidebar")} shortcut="Ctrl+B" side="bottom" onClick={onToggleSidebar} />
        )}
        <span className="fm-gap" />
        <IconButton icon={<ExternalLink />} label={t(L, "在浏览器中打开", "Open in browser")} side="bottom"
          onClick={() => openUrl(webUrl(site, screen))} />
        {acct.loggedIn && (
          <span className="fm-bell">
            <IconButton icon={<Bell />} label={unread ? t(L, `通知（${unread} 条未读）`, `Notifications (${unread} unread)`) : t(L, "通知", "Notifications")}
              side="bottom" active={screen.name === "notes"} onClick={() => screen.name !== "notes" && go({ name: "notes" })} />
            {unread > 0 && <span className="fm-badge">{unread > 99 ? "99+" : unread}</span>}
          </span>
        )}
        {screen.name !== "compose" && (
          <Button size="sm" variant="primary" onClick={() => go({ name: "compose" })}><Plus size={14} />{t(L, "发帖", "New post")}</Button>
        )}
      </div>
      <div className="pg-scroll">
        <div className="pg-wrap fm-wrap" key={key}>
          {screen.name === "list" && <ThreadList acct={acct} site={site} />}
          {screen.name === "thread" && <ThreadView key={screen.id} id={screen.id} replyId={screen.replyId} floor={screen.floor} acct={acct} site={site} />}
          {screen.name === "compose" && <Compose acct={acct} site={site} edit={screen.edit} />}
          {screen.name === "notes" && <Notes acct={acct} site={site} />}
          {screen.name === "user" && <UserPage id={screen.id} acct={acct} site={site} />}
        </div>
      </div>
    </div>
  );
}

/* ---------------- 列表 ---------------- */

interface Filters { category: string; sort: "active" | "new" | "top"; q: string; page: number; scope: "" | "mine" | "following" }
const useFilters = create<Filters & { set: (p: Partial<Filters>) => void }>((set) => ({
  category: "", sort: "active", q: "", page: 1, scope: "",
  set: (p) => set((s) => ({ ...s, ...p, page: p.page ?? 1 })),
}));
const PER = 20;

function ThreadList({ acct, site }: { acct: CommunityAccount; site: string }) {
  const L = useLang();
  const f = useFilters();
  const [q, setQ] = useState(f.q);
  const [data, setData] = useState<ThreadPage | null>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);
  const scope = acct.loggedIn ? f.scope : "";
  useEffect(() => {
    const h = window.setTimeout(() => q !== f.q && f.set({ q }), 400);
    return () => window.clearTimeout(h);
  }, [q]);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    setErr("");
    forum<ThreadPage>("list", { category: f.category, sort: f.sort, q: f.q, page: f.page, per: PER,
      author: scope === "mine" ? "me" : "", following: scope === "following" })
      .then((d) => { if (alive) setData(d); }, (e: ForumError) => { if (alive) setErr(e.message); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [f.category, f.sort, f.q, f.page, scope, acct.loggedIn]);
  const pages = data ? Math.max(1, Math.ceil(data.total / PER)) : 1;

  return (
    <>
      <h1 className="pg-title">{t(L, "社区", "Community")}</h1>
      <div className="fm-chips" role="tablist">
        {[{ id: "", zh: "全部", en: "All" }, ...CATS].map((c) => (
          <button key={c.id} role="tab" aria-selected={f.category === c.id} className={cx("fm-chip", f.category === c.id && "is-on")}
            onClick={() => f.set({ category: c.id })}>{L === "en" ? c.en : c.zh}</button>
        ))}
      </div>
      <div className="pg-toolbar fm-toolbar">
        <label className="pg-search">
          <Search />
          <input value={q} placeholder={t(L, "搜索标题、正文、标签", "Search titles, text and tags")} onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") f.set({ q }); if (e.key === "Escape") { setQ(""); f.set({ q: "" }); } }} />
          {q && <button className="pg-search-clear" aria-label={t(L, "清除", "Clear")} onClick={() => { setQ(""); f.set({ q: "" }); }}><X /></button>}
        </label>
        <Segmented size="sm" value={f.sort} onChange={(sort) => f.set({ sort })} options={[
          { key: "active", label: t(L, "最新回复", "Active") },
          { key: "new", label: t(L, "最新发布", "New") },
          { key: "top", label: t(L, "最热", "Top") },
        ]} />
        {acct.loggedIn && (
          <Segmented size="sm" value={scope || "all"} onChange={(s) => f.set({ scope: s === "all" ? "" : s })} options={[
            { key: "all", label: t(L, "全部", "Everyone") },
            { key: "following", label: t(L, "我关注的", "Following") },
            { key: "mine", label: t(L, "我发的", "Mine") },
          ]} />
        )}
        {loading && <Spinner size={13} />}
      </div>
      {f.sort === "top" && <div className="fm-faint fm-note">{t(L, "最近 30 天按点赞和回复数排序。", "Last 30 days, by likes and replies.")}</div>}
      {err ? <ForumErr err={err} /> : !data ? <div className="pg-loading"><Spinner size={18} /></div>
        : data.items.length === 0 ? (
          <Empty icon={<MessageSquare />} title={f.q ? t(L, "没有找到相关帖子", "No matching posts") : t(L, "这里还没有帖子", "No posts here yet")}
            desc={t(L, "有问题或想分享的经验，发一篇吧。", "Have a question or something to share? Start a post.")} />
        ) : (
          <ul className="fm-list">
            {data.items.map((it) => <ThreadRow key={it.id} it={it} site={site} />)}
          </ul>
        )}
      {data && pages > 1 && (
        <div className="fm-pager">
          <Button size="sm" variant="ghost" disabled={f.page <= 1} onClick={() => f.set({ page: f.page - 1 })}>{t(L, "上一页", "Previous")}</Button>
          <span className="fm-faint">{t(L, `第 ${f.page} / ${pages} 页 · 共 ${data.total} 篇`, `Page ${f.page} of ${pages} · ${data.total} posts`)}</span>
          <Button size="sm" variant="ghost" disabled={f.page >= pages} onClick={() => f.set({ page: f.page + 1 })}>{t(L, "下一页", "Next")}</Button>
        </div>
      )}
    </>
  );
}

function ThreadRow({ it, site }: { it: Thread; site: string }) {
  const L = useLang();
  const go = useForumNav((s) => s.go);
  const last = it.last_reply_user && it.reply_count ? it.last_reply_user : null;
  return (
    <li className="fm-row" role="button" tabIndex={0} onClick={() => go({ name: "thread", id: it.id })}
      onKeyDown={(e) => e.key === "Enter" && go({ name: "thread", id: it.id })}>
      <CommunityAvatar user={asUser(site, it.author)} className="fm-avatar is-lg" />
      <div className="fm-row-main">
        <div className="fm-row-title">
          <ThreadFlags it={it} />
          <span className="fm-row-text">{it.title}</span>
        </div>
        {it.excerpt && <div className="fm-row-excerpt">{it.excerpt}</div>}
        <div className="fm-row-meta">
          <span className="pg-tag">{catName(it.category, L)}</span>
          {it.tags.map((x) => <span key={x} className="fm-tag">#{x}</span>)}
          <span>{it.author?.name}</span>
          <span>·</span>
          <span>{last ? t(L, `${last.name} 回复于 ${relTime(it.last_reply_at, L)}`, `${last.name} replied ${relTime(it.last_reply_at, L)}`)
            : relTime(it.created_at, L)}</span>
        </div>
      </div>
      <div className="fm-row-stats">
        <span title={t(L, "回复", "Replies")}><MessageSquare size={12} />{it.reply_count}</span>
        <span title={t(L, "赞", "Likes")} className={cx(it.liked && "is-on")}><Heart size={12} />{it.like_count}</span>
        <span title={t(L, "浏览", "Views")}><Eye size={12} />{it.view_count}</span>
      </div>
    </li>
  );
}

/* ---------------- 发帖 / 编辑 ---------------- */

function Compose({ acct, site, edit }: { acct: CommunityAccount; site: string; edit?: Thread }) {
  const L = useLang();
  const nav = useForumNav();
  const admin = !!acct.user?.is_admin;
  const [category, setCategory] = useState(edit?.category || "question");
  const [title, setTitle] = useState(edit?.title || "");
  const [tags, setTags] = useState((edit?.tags || []).join(", "));
  const [body, setBody] = useState(edit?.body || "");
  const [files, setFiles] = useState<Media[]>(edit?.attachments || []);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ForumError | string | null>(null);

  if (!acct.loggedIn) {
    return (
      <>
        <Back />
        <h1 className="pg-title">{t(L, "发帖", "New post")}</h1>
        <LoginBox acct={acct} why={t(L, "登录社区账号后才能发帖：", "Sign in to your community account to post:")} />
      </>
    );
  }
  const tagList = tags.split(/[,，\s]+/).map((x) => x.trim().toLowerCase()).filter(Boolean);
  const submit = async () => {
    const tt = title.trim();
    if (tt.length < 5 || tt.length > 120) return setErr(t(L, "标题需要 5–120 个字", "Titles are 5–120 characters"));
    if (!body.trim()) return setErr(t(L, "正文不能为空", "The post can't be empty"));
    if (tagList.length > 5) return setErr(t(L, "标签最多 5 个", "Up to 5 tags"));
    const bad = tagList.find((x) => !/^[a-z0-9-]{1,32}$/.test(x));
    if (bad) return setErr(t(L, `标签只能用小写字母、数字和 -：${bad}`, `Tags use lowercase letters, digits and - only: ${bad}`));
    setErr(null);
    setBusy(true);
    const data = { category, title: tt, body, tags: tagList, attachments: files.map((m) => m.id) };
    try {
      const d = await forum<{ thread: Thread }>(edit ? "update" : "create", edit ? { id: edit.id, ...data } : data);
      pushToast(edit ? t(L, "帖子已更新", "Post updated") : t(L, "已发帖", "Posted"), "ok");
      if (edit) nav.back();
      else nav.go({ name: "thread", id: d.thread.id });
    } catch (e) {
      setErr(e as ForumError);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Back />
      <h1 className="pg-title">{edit ? t(L, "编辑帖子", "Edit post") : t(L, "发帖", "New post")}</h1>
      <div className="fm-form">
        <div className="fm-chips" role="radiogroup">
          {CATS.filter((c) => !c.admin || admin).map((c) => (
            <button key={c.id} role="radio" aria-checked={category === c.id} className={cx("fm-chip", category === c.id && "is-on")}
              onClick={() => setCategory(c.id)}>{L === "en" ? c.en : c.zh}</button>
          ))}
        </div>
        <TextInput value={title} maxLength={120} placeholder={t(L, "标题：具体说清问题或主题（5–120 字）", "Title: say exactly what it's about (5–120 characters)")}
          onChange={(e) => setTitle(e.target.value)} />
        <TextInput value={tags} placeholder={t(L, "标签（可选，最多 5 个，用逗号分开，如 vellum, pyro）", "Tags (optional, up to 5, comma-separated, e.g. vellum, pyro)")}
          onChange={(e) => setTags(e.target.value)} />
        <ForumEditor value={body} onChange={setBody} maxLength={20000} rows={14} site={site} threadId={edit?.id}
          placeholder={category === "question"
            ? t(L, "想做什么、做了什么、实际结果或报错原文、软件版本。可以粘贴截图。", "What you want, what you tried, the actual result or error text, and app versions. Paste screenshots directly.")
            : t(L, "正文（Markdown）", "Body (Markdown)")}
          onAttach={files.length < 5 ? (m) => setFiles((fs) => [...fs, m]) : undefined} onSubmit={submit} />
        {files.length > 0 && (
          <ul className="cm-files">
            {files.map((m) => (
              <li key={m.id}>
                <Paperclip size={13} /><span className="tr-mono">{m.name}</span><span className="cm-faint">{fmtSize(m.size)}</span>
                <IconButton size="sm" icon={<X />} label={t(L, "移除", "Remove")} onClick={() => setFiles((fs) => fs.filter((x) => x.id !== m.id))} />
              </li>
            ))}
          </ul>
        )}
        <div className="fm-faint">
          {t(L, "发出即公开，所有人都能看到。图片和附件计入你的作品空间；别人下载附件计入他们的下载额度。",
            "Posts are public as soon as you send them. Images and attachments count toward your storage; downloads count toward the downloader's quota.")}
        </div>
        <ForumErr err={err} />
        <div className="fm-actions">
          <Button size="sm" variant="ghost" onClick={nav.back}>{t(L, "取消", "Cancel")}</Button>
          <Button size="sm" variant="primary" disabled={busy} onClick={submit}>
            {busy && <Spinner size={12} />}{edit ? t(L, "保存", "Save") : t(L, "发帖", "Post")}
          </Button>
        </div>
      </div>
    </>
  );
}

/* ---------------- 通知 ---------------- */

function noteText(n: Note, L: Lang): ReactNode {
  const who = <b>{n.actor?.name || t(L, "有人", "Someone")}</b>;
  const title = n.thread ? <span className="fm-note-title">「{n.thread.title}」</span> : null;
  const fl = n.floor ? t(L, ` #${n.floor}`, ` #${n.floor}`) : "";
  switch (n.kind) {
    case "reply": return <>{who}{t(L, " 回复了你的帖子", " replied to your post")}{title}</>;
    case "follow": return <>{who}{t(L, " 在你关注的帖子里回复了", " replied in a post you follow")}{title}</>;
    case "quote": return <>{who}{t(L, " 引用了你的回复", " quoted you in")}{title}{fl}</>;
    case "mention": return <>{who}{t(L, " 提到了你", " mentioned you in")}{title}{fl}</>;
    case "solved": return <>{who}{t(L, " 把你的回复标为已解决", " marked your reply as the solution in")}{title}</>;
    case "removed": return <>{t(L, "你的内容被管理员移除", "An admin removed your content in")}{title}{n.note ? t(L, `：${n.note}`, `: ${n.note}`) : ""}</>;
    default: return <>{who}{title}</>;
  }
}

function Notes({ acct, site }: { acct: CommunityAccount; site: string }) {
  const L = useLang();
  const go = useForumNav((s) => s.go);
  const setUnread = useForumUnread((s) => s.set);
  const [items, setItems] = useState<Note[] | null>(null);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const load = (before = 0) => {
    setBusy(true);
    forum<{ items: Note[]; unread: number; more: boolean }>("notifications", { before, per: 30 })
      .then((d) => {
        setItems((cur) => (before && cur ? [...cur, ...d.items] : d.items));
        setMore(!!d.more);
        setUnread(Number(d.unread) || 0);
        setErr("");
      }, (e: ForumError) => setErr(e.message))
      .finally(() => setBusy(false));
  };
  useEffect(() => {
    if (acct.loggedIn) load();
  }, [acct.loggedIn]);
  if (!acct.loggedIn) {
    return (
      <>
        <Back />
        <h1 className="pg-title">{t(L, "通知", "Notifications")}</h1>
        <LoginBox acct={acct} why={t(L, "登录社区账号后查看通知：", "Sign in to your community account to see notifications:")} />
      </>
    );
  }
  const markRead = (ids: number[] | "all") => {
    forum<{ unread: number }>("read", ids === "all" ? { all: true } : { ids })
      .then((d) => {
        setUnread(Number(d.unread) || 0);
        setItems((cur) => (cur || []).map((n) => (ids === "all" || ids.includes(n.id) ? { ...n, read: true } : n)));
      }, (e: ForumError) => pushToast(e.message, "error"));
  };
  const open = (n: Note) => {
    if (!n.read) markRead([n.id]);
    if (n.thread && n.thread.status !== "deleted") go({ name: "thread", id: n.thread.id, replyId: n.reply_id || undefined, floor: n.floor || undefined });
  };
  const anyUnread = (items || []).some((n) => !n.read);

  return (
    <>
      <Back />
      <div className="fm-head-row">
        <h1 className="pg-title">{t(L, "通知", "Notifications")}</h1>
        {anyUnread && <Button size="sm" variant="ghost" onClick={() => markRead("all")}>{t(L, "全部标为已读", "Mark all as read")}</Button>}
      </div>
      {err ? <ForumErr err={err} /> : !items ? <div className="pg-loading"><Spinner size={18} /></div>
        : items.length === 0 ? <Empty icon={<Bell />} title={t(L, "还没有通知", "No notifications yet")}
          desc={t(L, "有人回复、引用或 @ 你，或者你关注的帖子有新回复时，会出现在这里。", "Replies, quotes, mentions and new replies in posts you follow show up here.")} />
        : (
          <ul className="fm-notes">
            {items.map((n) => (
              <li key={n.id} className={cx("fm-note-row", !n.read && "is-unread")} role="button" tabIndex={0}
                onClick={() => open(n)} onKeyDown={(e) => e.key === "Enter" && open(n)}>
                <CommunityAvatar user={asUser(site, n.actor)} className="fm-avatar" />
                <div className="fm-note-main">
                  <div>{noteText(n, L)}</div>
                  <div className="fm-faint">{relTime(n.created_at, L)}{n.thread?.status === "removed" ? t(L, " · 帖子已被移除", " · post removed") : ""}</div>
                </div>
                {!n.read && <span className="fm-dot" aria-label={t(L, "未读", "Unread")} />}
              </li>
            ))}
          </ul>
        )}
      {more && (
        <div className="fm-pager">
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => load(items?.[items.length - 1]?.id || 0)}>
            {busy && <Spinner size={12} />}{t(L, "加载更早的", "Load older")}
          </Button>
        </div>
      )}
    </>
  );
}

/* ---------------- 个人主页 ---------------- */

function UserPage({ id, acct, site }: { id: number; acct: CommunityAccount; site: string }) {
  const L = useLang();
  const go = useForumNav((s) => s.go);
  const [p, setP] = useState<Profile | null>(null);
  const [err, setErr] = useState("");
  const [tab, setTab] = useState<"threads" | "replies">("threads");
  const [threads, setThreads] = useState<Thread[] | null>(null);
  const [replies, setReplies] = useState<Reply[] | null>(null);
  const [editing, setEditing] = useState(false);
  const [bio, setBio] = useState("");
  const [saving, setSaving] = useState(false);
  const mine = acct.loggedIn && acct.user?.id === id;
  useEffect(() => {
    forum<Profile>("profile", { id }).then(setP, (e: ForumError) => setErr(e.message));
    forum<ThreadPage>("list", { author: String(id), sort: "new", per: 20 }).then((d) => setThreads(d.items), () => setThreads([]));
  }, [id]);
  useEffect(() => {
    if (tab === "replies" && !replies) forum<{ items: Reply[] }>("user_replies", { id }).then((d) => setReplies(d.items), () => setReplies([]));
  }, [tab]);
  const saveBio = async () => {
    setSaving(true);
    try {
      await forum("bio", { bio });
      setP((cur) => (cur ? { ...cur, user: { ...cur.user, bio: bio.trim() } } : cur));
      setEditing(false);
      pushToast(t(L, "简介已更新", "Bio updated"), "ok");
    } catch (e) {
      pushToast((e as ForumError).message, "error");
    } finally {
      setSaving(false);
    }
  };
  if (err) return <><Back /><ForumErr err={err} /></>;
  if (!p) return <><Back /><div className="pg-loading"><Spinner size={18} /></div></>;
  const u = p.user;
  return (
    <>
      <Back />
      <div className="fm-profile">
        <CommunityAvatar user={asUser(site, u)} className="fm-avatar is-xl" />
        <div className="fm-profile-main">
          <h1 className="pg-title fm-profile-name">{u.name}{u.is_admin && <span className="pg-tag is-accent">{t(L, "管理员", "Admin")}</span>}</h1>
          {editing ? (
            <div className="fm-form">
              <TextArea value={bio} maxLength={200} rows={3} autoFocus onChange={(e) => setBio(e.target.value)}
                placeholder={t(L, "一句话介绍自己（最多 200 字）", "A line about yourself (up to 200 characters)")} />
              <div className="fm-actions">
                <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>{t(L, "取消", "Cancel")}</Button>
                <Button size="sm" variant="primary" disabled={saving} onClick={saveBio}>{saving && <Spinner size={12} />}{t(L, "保存", "Save")}</Button>
              </div>
            </div>
          ) : (
            <div className="fm-bio">
              {u.bio || <span className="fm-faint">{mine ? t(L, "还没有写简介", "No bio yet") : ""}</span>}
              {mine && <IconButton size="sm" icon={<Pencil />} label={t(L, "编辑简介", "Edit bio")} onClick={() => { setBio(u.bio); setEditing(true); }} />}
            </div>
          )}
          <div className="fm-faint fm-stats">
            {[t(L, `${p.stats.threads} 篇帖子`, `${p.stats.threads} posts`), t(L, `${p.stats.replies} 条回复`, `${p.stats.replies} replies`),
              t(L, `${p.stats.posts} 个作品`, `${p.stats.posts} works`), t(L, `获赞 ${p.stats.likes}`, `${p.stats.likes} likes`),
              t(L, `${new Date(u.created_at * 1000).toLocaleDateString()} 加入`, `Joined ${new Date(u.created_at * 1000).toLocaleDateString()}`),
              u.github ? `GitHub · ${u.github}` : ""].filter(Boolean).join("  ·  ")}
          </div>
        </div>
      </div>
      <div className="fm-head-row">
        <Segmented size="sm" value={tab} onChange={setTab} options={[
          { key: "threads", label: t(L, "帖子", "Posts") }, { key: "replies", label: t(L, "回复", "Replies") }]} />
        {p.stats.posts > 0 && (
          <Button size="sm" variant="ghost" onClick={() => openUrl(userWebUrl(site, id))}><ExternalLink size={13} />{t(L, "在网站上看作品", "See works on the website")}</Button>
        )}
      </div>
      {tab === "threads" ? (
        !threads ? <div className="pg-loading"><Spinner size={18} /></div>
          : threads.length === 0 ? <div className="fm-faint fm-note">{t(L, "还没有发过帖子。", "No posts yet.")}</div>
          : <ul className="fm-list">{threads.map((it) => <ThreadRow key={it.id} it={it} site={site} />)}</ul>
      ) : (
        !replies ? <div className="pg-loading"><Spinner size={18} /></div>
          : replies.length === 0 ? <div className="fm-faint fm-note">{t(L, "还没有回复过。", "No replies yet.")}</div>
          : (
            <ul className="fm-list">
              {replies.map((r) => (
                <li key={r.id} className="fm-row" role="button" tabIndex={0}
                  onClick={() => r.thread && go({ name: "thread", id: r.thread.id, replyId: r.id, floor: r.floor })}>
                  <div className="fm-row-main">
                    <div className="fm-row-title"><span className="fm-row-text">{r.thread?.title}</span><span className="fm-faint">#{r.floor}</span></div>
                    <div className="fm-row-excerpt">{r.excerpt}</div>
                    <div className="fm-row-meta"><span>{relTime(r.created_at, L)}</span></div>
                  </div>
                </li>
              ))}
            </ul>
          )
      )}
    </>
  );
}
