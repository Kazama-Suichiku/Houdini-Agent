// 浏览器 mock 模式下「社区」面板（帖子）的合成数据：communityForum(rid, op, args) 按 Python 侧
// community_forum_mixin 的约定，稍后用 communityForumResult 信号回结果。只在 dev 里用。
import { emitLocal } from "../bridge";

const signal = (name: string, ...args: unknown[]) => emitLocal("signal", { target: "controller", name, args });
const now = Math.floor(Date.now() / 1000);
const H = 3600;
const D = 86400;

const img = (hue: number, label: string) =>
  "data:image/svg+xml;utf8," + encodeURIComponent(
    `<svg xmlns='http://www.w3.org/2000/svg' width='640' height='300'><defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'><stop offset='0' stop-color='hsl(${hue},30%,70%)'/><stop offset='1' stop-color='hsl(${hue + 40},25%,35%)'/></linearGradient></defs><rect width='640' height='300' fill='url(#g)'/><text x='20' y='280' font-family='sans-serif' font-size='18' fill='rgba(255,255,255,.85)'>${label}</text></svg>`);

const users = [
  { id: 3, name: "kazama", avatar: "" },
  { id: 7, name: "lin_fx", avatar: "" },
  { id: 9, name: "Mira", avatar: "" },
  { id: 12, name: "toolsmith", avatar: "" },
  { id: 15, name: "老周", avatar: "" },
];
const u = (id: number) => users.find((x) => x.id === id)!;

let nextId = 120;
let nextReply = 900;
let nextMedia = 1;

interface MThread { [k: string]: any }
const threads: MThread[] = [
  { id: 101, category: "question", title: "Vellum 布料在碰撞体边缘一直抖，怎么调都停不下来", tags: ["vellum", "cloth"], author: u(7),
    body: "", html: `<p>场景是一块布落在桌角上，<strong>Substeps</strong> 已经加到 10，<code>Constraint Iterations</code> 200，边缘还是抖。</p>
<p><img src="${img(210, "viewport.png")}" alt="viewport" width="640" height="300"></p>
<ul><li>Houdini 21.0.440</li><li>碰撞体是 VDB 转回来的多边形</li></ul>
<pre><code class="language-vex">@pscale = 0.002;
</code></pre>
<p>之前 <a class="mention" href="/community/user.html?id=9">@Mira</a> 提过类似的问题，参考 <a href="/community/thread.html?id=104">这个帖子</a>，或者官方文档 <a href="https://www.sidefx.com/docs/houdini/vellum/" rel="nofollow ugc">Vellum</a>。</p>`,
    reply_count: 3, like_count: 5, view_count: 132, created_at: now - 5 * H, last_reply_at: now - 40 * 60, last_reply_user: u(9),
    solved_reply_id: 902, attachments: [{ id: "att1", kind: "file", name: "cloth_table.hiplc", size: 2483012, downloads: 4 }] },
  { id: 102, category: "share", title: "用 Agent 两句话做出可调的程序化石墙（附 HDA）", tags: ["hda", "procedural"], author: u(12),
    html: "<p>分享一下流程……</p>", reply_count: 8, like_count: 21, view_count: 640, created_at: now - 2 * D, last_reply_at: now - 3 * H,
    last_reply_user: u(3), featured: true },
  { id: 103, category: "announce", title: "社区帖子功能上线：提问、分享、通知都在这里", tags: [], author: u(15),
    html: "<p>欢迎大家在这里讨论。</p>", reply_count: 2, like_count: 34, view_count: 1500, created_at: now - 3 * D, last_reply_at: now - 1 * D,
    last_reply_user: u(7), pinned: true, locked: true },
  { id: 104, category: "question", title: "Pyro 爆炸缓存太大，有什么压缩思路？", tags: ["pyro", "vdb"], author: u(9),
    html: "<p>单帧 1.2 GB……</p>", reply_count: 0, like_count: 1, view_count: 22, created_at: now - 9 * H, last_reply_at: now - 9 * H },
  { id: 105, category: "feedback", title: "建议：场景面板支持 ramp 参数", tags: ["scene-panels"], author: u(3),
    html: "<p>现在 ramp 只能显示不能改。</p>", reply_count: 1, like_count: 6, view_count: 80, created_at: now - 4 * D, last_reply_at: now - 2 * D,
    last_reply_user: u(15) },
  { id: 106, category: "works", title: "松林散布工具更新到 1.2：按坡度和朝向分布", tags: ["scatter"], author: u(12),
    html: "<p>更新说明……</p>", reply_count: 4, like_count: 12, view_count: 300, created_at: now - 6 * D, last_reply_at: now - 5 * D,
    last_reply_user: u(9), post: { id: "k3x9a2b1", title: "松林散布工具" } },
];
const base = (t: MThread): MThread => ({
  category_name: "", excerpt: (t.html || "").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim().slice(0, 120),
  status: "published", pinned: false, featured: false, locked: false, solved: !!t.solved_reply_id, solved_reply_id: null,
  edited_at: null, last_reply_user: null, post: null, url: `/community/thread.html?id=${t.id}`, body: t.body || "(markdown)",
  attachments: [], ...t,
});

const replies: Record<number, any[]> = {
  101: [
    { id: 901, floor: 1, author: u(3), html: "<p>先看看碰撞体法线是不是反的？VDB 转回来有时候会翻。</p>", like_count: 1, created_at: now - 4 * H },
    { id: 902, floor: 2, author: u(9), html: "<p>把 <code>Collision Padding</code> 调小到 0.001，再打开 <strong>Static Threshold</strong>，我这边就不抖了。</p>",
      like_count: 6, created_at: now - 3 * H, edited_at: now - 2 * H },
    { id: 903, floor: 3, author: u(7), html: "<p>果然是 padding 的问题，谢谢！</p>", like_count: 0, created_at: now - 40 * 60,
      quote: { id: 902, floor: 2, author: u(9), excerpt: "把 Collision Padding 调小到 0.001，再打开 Static Threshold，我这边就不抖了。" } },
  ],
};

const notes = [
  { id: 51, kind: "reply", actor: u(9), note: "", read: false, created_at: now - 3 * H, thread: { id: 101, title: threads[0].title, status: "published" }, reply_id: 902, floor: 2 },
  { id: 50, kind: "mention", actor: u(12), note: "", read: false, created_at: now - 5 * H, thread: { id: 102, title: threads[1].title, status: "published" }, reply_id: null, floor: null },
  { id: 49, kind: "solved", actor: u(7), note: "", read: true, created_at: now - 1 * D, thread: { id: 105, title: threads[4].title, status: "published" }, reply_id: null, floor: null },
  { id: 48, kind: "removed", actor: null, note: "广告内容", read: true, created_at: now - 3 * D, thread: { id: 104, title: threads[3].title, status: "published" }, reply_id: null, floor: null },
];

type Ctx = { loggedIn: () => boolean; me: () => any };

function needLogin(c: Ctx) {
  if (!c.loggedIn()) throw { error: "登录已失效，请重新登录社区账号", code: "unauthorized" };
}

function list(a: any, c: Ctx) {
  let items = threads.map(base);
  if (a.category) items = items.filter((t) => t.category === a.category);
  if (a.q) items = items.filter((t) => (t.title + t.tags.join(" ")).toLowerCase().includes(String(a.q).toLowerCase()));
  if (a.author === "me") items = items.filter((t) => t.author.id === c.me().id);
  else if (a.author) items = items.filter((t) => String(t.author.id) === String(a.author));
  if (a.following) items = items.filter((t) => t.following);
  if (a.sort === "new") items.sort((x, y) => y.created_at - x.created_at);
  else if (a.sort === "top") items.sort((x, y) => y.like_count * 2 + y.reply_count - (x.like_count * 2 + x.reply_count));
  else items.sort((x, y) => (a.q || a.author ? 0 : Number(y.pinned) - Number(x.pinned)) || y.last_reply_at - x.last_reply_at);
  const per = Number(a.per) || 20;
  const page = Number(a.page) || 1;
  return { items: items.slice((page - 1) * per, page * per).map((t) => ({ ...t, can_edit: c.loggedIn() && t.author.id === c.me().id })), total: items.length, page, per };
}

function find(id: number) {
  const t = threads.find((x) => x.id === Number(id));
  if (!t) throw { error: "帖子不存在或已删除", code: "not_found" };
  return t;
}

const ops: Record<string, (a: any, c: Ctx) => any> = {
  list,
  thread: (a, c) => {
    const t = find(a.id);
    t.view_count = (t.view_count || 0) + 1;
    return { thread: { ...base(t), can_edit: c.loggedIn() && t.author.id === c.me().id } };
  },
  replies: (a, c) => {
    const t = find(a.id);
    const items = (replies[t.id] || []).map((r) => ({ thread_id: t.id, status: "published", body: "(markdown)", edited_at: null, quote: null,
      liked: false, ...r, solved: r.id === t.solved_reply_id, can_edit: c.loggedIn() && r.author?.id === c.me().id }));
    const solved = items.find((r) => r.solved) || null;
    return { items, total: items.length, page: 1, per: 50, solved };
  },
  create: (a, c) => {
    needLogin(c);
    const t = { id: nextId++, category: a.category, title: a.title, tags: a.tags || [], author: { id: c.me().id, name: c.me().name, avatar: "" },
      body: a.body, html: `<p>${String(a.body).replace(/</g, "&lt;").replace(/\n/g, "<br>")}</p>`, reply_count: 0, like_count: 0, view_count: 0,
      created_at: now, last_reply_at: Math.floor(Date.now() / 1000), following: true };
    threads.unshift(t);
    return { thread: base(t) };
  },
  update: (a, c) => {
    needLogin(c);
    const t = find(a.id);
    Object.assign(t, { title: a.title, body: a.body, category: a.category, tags: a.tags, edited_at: Math.floor(Date.now() / 1000),
      html: `<p>${String(a.body).replace(/</g, "&lt;").replace(/\n/g, "<br>")}</p>` });
    return { thread: base(t) };
  },
  delete: (a, c) => {
    needLogin(c);
    threads.splice(threads.indexOf(find(a.id)), 1);
    return { ok: true };
  },
  like: (a, c) => {
    needLogin(c);
    const t = find(a.id);
    const on = a.on ?? !t.liked;
    if (on !== !!t.liked) t.like_count += on ? 1 : -1;
    t.liked = on;
    return { liked: on, like_count: t.like_count };
  },
  follow: (a, c) => {
    needLogin(c);
    const t = find(a.id);
    t.following = a.on ?? !t.following;
    return { following: t.following };
  },
  report: (_a, c) => { needLogin(c); return { ok: true }; },
  reply_report: (_a, c) => { needLogin(c); return { ok: true }; },
  solve: (a, c) => {
    needLogin(c);
    const t = find(a.id);
    t.solved_reply_id = a.reply_id || null;
    return { thread: base(t) };
  },
  reply: (a, c) => {
    needLogin(c);
    const t = find(a.id);
    const list = (replies[t.id] = replies[t.id] || []);
    const q = list.find((r) => r.id === a.quote_id);
    const r = { id: nextReply++, floor: list.length + 1, author: { id: c.me().id, name: c.me().name, avatar: "" }, body: a.body,
      html: `<p>${String(a.body).replace(/</g, "&lt;").replace(/\n/g, "<br>")}</p>`, like_count: 0, created_at: Math.floor(Date.now() / 1000),
      quote: q ? { id: q.id, floor: q.floor, author: q.author, excerpt: q.html.replace(/<[^>]+>/g, "").slice(0, 140) } : null };
    list.push(r);
    t.reply_count += 1;
    t.last_reply_at = r.created_at;
    t.last_reply_user = r.author;
    return { reply: { ...r, thread_id: t.id, status: "published", can_edit: true } };
  },
  reply_edit: (a, c) => {
    needLogin(c);
    for (const list of Object.values(replies)) {
      const r = list.find((x) => x.id === a.id);
      if (r) {
        Object.assign(r, { body: a.body, html: `<p>${String(a.body).replace(/</g, "&lt;")}</p>`, edited_at: Math.floor(Date.now() / 1000) });
        return { reply: { ...r, status: "published", can_edit: true } };
      }
    }
    throw { error: "回复不存在", code: "not_found" };
  },
  reply_delete: (_a, c) => { needLogin(c); return { ok: true }; },
  reply_like: (a, c) => {
    needLogin(c);
    for (const list of Object.values(replies)) {
      const r = list.find((x) => x.id === a.id);
      if (r) {
        const on = a.on ?? !r.liked;
        if (on !== !!r.liked) r.like_count += on ? 1 : -1;
        r.liked = on;
        return { liked: on, like_count: r.like_count };
      }
    }
    throw { error: "回复不存在", code: "not_found" };
  },
  upload: (a, c) => {
    needLogin(c);
    const name = String(a.path || "screenshot.png").split(/[\\/]/).pop();
    return { media: { id: `mock${String(nextMedia++).padStart(12, "0")}`, kind: a.kind || "image", name, size: 184000 }, quota: {} };
  },
  download: (a, c) => {
    needLogin(c);
    if (a.id === "att1") throw { error: "本月下载额度不够：这个文件 2.4 MB，本月还剩 1.1 MB，1/1 重置", code: "quota_download" };
    return { url: "https://houdini-agent.com/api/community/dl/mock", quota: {} };
  },
  notifications: (_a, c) => { needLogin(c); return { items: notes, unread: notes.filter((n) => !n.read).length, more: false }; },
  unread: (_a, c) => { needLogin(c); return { unread: notes.filter((n) => !n.read).length }; },
  read: (a, c) => {
    needLogin(c);
    notes.forEach((n) => { if (a.all || (a.ids || []).includes(n.id)) n.read = true; });
    return { unread: notes.filter((n) => !n.read).length };
  },
  profile: (a) => {
    const x = users.find((y) => y.id === Number(a.id)) || u(3);
    return { user: { ...x, bio: x.id === 9 ? "做特效的，Vellum / Pyro 都在折腾。" : "", github: x.id === 12 ? "toolsmith" : "", created_at: now - 120 * D, is_admin: x.id === 15 },
      stats: { threads: threads.filter((t) => t.author.id === x.id).length, replies: 4, posts: x.id === 12 ? 2 : 0, likes: 18 } };
  },
  user_replies: (a) => ({ items: Object.entries(replies).flatMap(([tid, list]) => list.filter((r) => r.author?.id === Number(a.id))
    .map((r) => ({ ...r, thread: { id: Number(tid), title: find(Number(tid)).title }, excerpt: r.html.replace(/<[^>]+>/g, "") }))), page: 1, per: 20 }),
  users: (a) => ({ items: users.filter((x) => x.name.toLowerCase().startsWith(String(a.q || "").toLowerCase())).slice(0, 8) }),
  bio: (_a, c) => { needLogin(c); return { user: c.me() }; },
};

export function forumHandlers(c: Ctx): Record<string, (...a: any[]) => any> {
  const reply = (rid: string, op: string, fn: () => any) => setTimeout(() => {
    let out: any;
    try {
      out = { rid, op, ok: true, data: fn() };
    } catch (e: any) {
      out = { rid, op, ok: false, error: e?.error || String(e), code: e?.code || "" };
    }
    signal("communityForumResult", JSON.stringify(out));
  }, 220);
  return {
    communityForum: (rid: string, op: string, js: string) => {
      const fn = ops[op];
      reply(rid, op, () => {
        if (!fn) throw { error: "未知操作：" + op, code: "invalid" };
        return fn(JSON.parse(js || "{}"), c);
      });
    },
    communityForumPasteImage: (rid: string) => reply(rid, "upload", () => ops.upload({ path: "clipboard.png", kind: "image" }, c)),
    communityThreadPost: () => signal("toast", "（mock）开始上传并发帖"),
    pickFile: (title: string) => (/图片|image/i.test(String(title)) ? "D:/shots/viewport.png" : "D:/projects/cloth_table.hiplc"),
  };
}
