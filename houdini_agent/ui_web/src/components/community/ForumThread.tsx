// 「社区」帖子详情：正文、附件下载、点赞 / 关注 / 编辑 / 删除 / 举报，楼层回复（引用、@、点赞、编辑、删除、标为已解决）和回复框。
import { useEffect, useRef, useState } from "react";
import {
  AtSign, Bell, BellOff, CheckCircle2, CornerDownRight, Download, Flag, Heart, MoreHorizontal, Paperclip, Pencil, Quote, Trash2, X,
} from "lucide-react";
import { t, useLang } from "../../hooks";
import { Button, IconButton, MenuButton, Spinner, cx, pushToast, type MenuItem } from "../ui";
import { Modal, TextArea } from "../dialogs/kit";
import type { CommunityAccount } from "./account";
import { fmtSize } from "./PublishCard";
import { ForumEditor, ForumErr } from "./ForumEditor";
import { Back, HtmlBody, LoginBox, ThreadFlags, Who, openUrl } from "./forumParts";
import { ForumError, catName, forum, useForumNav, type Reply, type ReplyPage, type Thread } from "./forumApi";

const PER = 50;

export function ThreadView({ id, replyId, floor, acct, site }: { id: number; replyId?: number; floor?: number; acct: CommunityAccount; site: string }) {
  const L = useLang();
  const nav = useForumNav();
  const [th, setTh] = useState<Thread | null>(null);
  const [err, setErr] = useState("");
  const [page, setPage] = useState(floor ? Math.max(1, Math.ceil(floor / PER)) : 1);
  const [rp, setRp] = useState<ReplyPage | null>(null);
  const [draft, setDraft] = useState("");
  const [quote, setQuote] = useState<Reply | null>(null);
  const [sending, setSending] = useState(false);
  const [sendErr, setSendErr] = useState<ForumError | null>(null);
  const [report, setReport] = useState<{ kind: "thread" | "reply"; id: number } | null>(null);
  const [confirmDel, setConfirmDel] = useState<{ kind: "thread" | "reply"; id: number } | null>(null);
  const [dlErr, setDlErr] = useState<ForumError | null>(null);
  const [dl, setDl] = useState("");
  const [jump, setJump] = useState<number | undefined>(replyId);
  const composer = useRef<HTMLDivElement>(null);

  const loadThread = () => forum<{ thread: Thread }>("thread", { id }).then((d) => setTh(d.thread), (e: ForumError) => setErr(e.message));
  const loadReplies = (p = page) => forum<ReplyPage>("replies", { id, page: p, per: PER })
    .then((d) => setRp(d), (e: ForumError) => pushToast(e.message, "error"));
  useEffect(() => {
    loadThread();
  }, [id, acct.loggedIn]);
  useEffect(() => {
    loadReplies(page);
  }, [id, page, acct.loggedIn]);
  // 从通知 / 链接跳到某一楼
  useEffect(() => {
    if (!jump || !rp) return;
    const el = document.getElementById(`fr-${jump}`);
    if (el) {
      el.scrollIntoView({ block: "center" });
      el.classList.add("is-flash");
      window.setTimeout(() => el.classList.remove("is-flash"), 1600);
      setJump(undefined);
    }
  }, [rp, jump]);

  if (err) return <><Back /><ForumErr err={err} /></>;
  if (!th) return <><Back /><div className="pg-loading"><Spinner size={18} /></div></>;

  const pages = rp ? Math.max(1, Math.ceil(rp.total / PER)) : 1;
  const canSolve = th.category === "question" && !!th.can_edit;
  const needLogin = () => {
    if (acct.loggedIn) return false;
    pushToast(t(L, "请先登录社区账号（在页面底部的回复框登录）", "Sign in to your community account first (at the reply box below)"), "error");
    composer.current?.scrollIntoView({ block: "center" });
    return true;
  };
  const act = async <T,>(op: string, args: Record<string, unknown>, done?: (d: T) => void) => {
    if (needLogin()) return;
    try {
      const d = await forum<T>(op, args);
      done?.(d);
    } catch (e) {
      pushToast((e as ForumError).message, "error");
    }
  };
  const patchReply = (rid: number, p: Partial<Reply>) =>
    setRp((cur) => (cur ? { ...cur, items: cur.items.map((r) => (r.id === rid ? { ...r, ...p } : r)) } : cur));
  const send = async () => {
    if (!draft.trim()) return;
    setSending(true);
    setSendErr(null);
    try {
      const d = await forum<{ reply: Reply }>("reply", { id, body: draft, quote_id: quote?.id || null });
      setDraft("");
      setQuote(null);
      const last = Math.max(1, Math.ceil(d.reply.floor / PER));
      setJump(d.reply.id);
      if (last !== page) setPage(last);
      else loadReplies(last);
      setTh((cur) => (cur ? { ...cur, reply_count: cur.reply_count + 1, following: true } : cur));
    } catch (e) {
      setSendErr(e as ForumError);
    } finally {
      setSending(false);
    }
  };
  const download = async (mid: string) => {
    if (needLogin()) return;
    setDl(mid);
    setDlErr(null);
    try {
      const d = await forum<{ url: string }>("download", { id: mid });
      openUrl(d.url);
      pushToast(t(L, "已在浏览器里开始下载（链接 1 小时内有效）", "Download started in your browser (the link works for 1 hour)"), "ok");
    } catch (e) {
      setDlErr(e as ForumError);
    } finally {
      setDl("");
    }
  };
  const doDelete = async () => {
    const c = confirmDel;
    setConfirmDel(null);
    if (!c) return;
    if (c.kind === "thread") {
      await act("delete", { id: c.id }, () => {
        pushToast(t(L, "帖子已删除", "Post deleted"), "ok");
        nav.back();
      });
    } else {
      await act("reply_delete", { id: c.id }, () => patchReply(c.id, { status: "deleted", html: "", body: "", author: null }));
    }
  };
  const quoteReply = (r: Reply) => {
    setQuote(r);
    composer.current?.scrollIntoView({ block: "center" });
  };
  const mentionReply = (r: Reply) => {
    if (r.author?.name) setDraft((d) => `${d}${d && !d.endsWith(" ") && !d.endsWith("\n") ? " " : ""}@${r.author!.name} `);
    composer.current?.scrollIntoView({ block: "center" });
  };

  const threadMenu: MenuItem[] = [
    ...(th.can_edit ? [
      { key: "edit", icon: <Pencil />, label: t(L, "编辑", "Edit"), onSelect: () => nav.go({ name: "compose", edit: th }) },
      { key: "del", icon: <Trash2 />, label: t(L, "删除", "Delete"), danger: true, onSelect: () => setConfirmDel({ kind: "thread", id: th.id }) },
      { key: "sep", label: "", separator: true },
    ] : []),
    { key: "report", icon: <Flag />, label: t(L, "举报", "Report"), onSelect: () => !needLogin() && setReport({ kind: "thread", id: th.id }) },
  ];

  return (
    <>
      <Back />
      <div className="fm-thread-head">
        <div className="fm-row-title"><ThreadFlags it={th} /><span className="pg-tag">{catName(th.category, L)}</span>
          {th.tags.map((x) => <span key={x} className="fm-tag">#{x}</span>)}</div>
        <h1 className="pg-title fm-thread-title">{th.title}</h1>
        <div className="fm-thread-meta">
          <Who a={th.author} site={site} at={th.created_at} edited={th.edited_at} />
          <span className="fm-faint">{t(L, `${th.view_count} 次浏览`, `${th.view_count} views`)}</span>
        </div>
      </div>
      {th.status === "removed" && <div className="fm-err">{t(L, "这个帖子已被管理员移除，只有你和管理员能看到。", "An admin removed this post. Only you and admins can see it.")}</div>}
      <HtmlBody html={th.html || ""} site={site} />
      {th.post && (
        <button className="fm-linked" onClick={() => openUrl(`${site}/community/post.html?id=${th.post!.id}`)}>
          <CornerDownRight size={13} />{t(L, "关联作品：", "Linked work: ")}{th.post.title}
        </button>
      )}
      {(th.attachments || []).length > 0 && (
        <ul className="cm-files fm-attach">
          {th.attachments!.map((m) => (
            <li key={m.id}>
              <Paperclip size={13} /><span className="tr-mono">{m.name}</span>
              <span className="cm-faint">{fmtSize(m.size)}{m.downloads ? t(L, ` · ${m.downloads} 次下载`, ` · ${m.downloads} downloads`) : ""}</span>
              <Button size="sm" variant="ghost" disabled={dl === m.id} onClick={() => download(m.id)}>
                {dl === m.id ? <Spinner size={12} /> : <Download size={13} />}{t(L, "下载", "Download")}
              </Button>
            </li>
          ))}
        </ul>
      )}
      {(th.attachments || []).length > 0 && (
        <div className="fm-faint">{t(L, "下载附件计入你的每月下载额度（自己的附件不计）。", "Attachment downloads count toward your monthly download quota (your own don't).")}</div>
      )}
      <ForumErr err={dlErr} />

      <div className="fm-actbar">
        <Button size="sm" variant={th.liked ? "secondary" : "ghost"} className={cx(th.liked && "fm-on")}
          onClick={() => act<{ liked: boolean; like_count: number }>("like", { id: th.id, on: !th.liked },
            (d) => setTh((c) => (c ? { ...c, liked: d.liked, like_count: d.like_count } : c)))}>
          <Heart size={13} />{th.like_count || ""} {t(L, "赞", "Like")}
        </Button>
        {acct.loggedIn && (
          <Button size="sm" variant="ghost" title={t(L, "关注后有新回复会通知你", "Get notified about new replies")}
            onClick={() => act<{ following: boolean }>("follow", { id: th.id, on: !th.following },
              (d) => setTh((c) => (c ? { ...c, following: d.following } : c)))}>
            {th.following ? <BellOff size={13} /> : <Bell size={13} />}{th.following ? t(L, "取消关注", "Unfollow") : t(L, "关注", "Follow")}
          </Button>
        )}
        <span className="fm-gap" />
        <MenuButton placement="bottom-end" items={threadMenu} trigger={({ onClick, ref }) => (
          <span ref={ref}><IconButton size="sm" icon={<MoreHorizontal />} label={t(L, "更多", "More")} onClick={onClick} /></span>
        )} />
      </div>

      {rp?.solved && (
        <button className="fm-solved-jump" onClick={() => {
          const f = rp.solved!.floor;
          const p = Math.max(1, Math.ceil(f / PER));
          setJump(rp.solved!.id);
          if (p !== page) setPage(p);
        }}>
          <CheckCircle2 size={14} />{t(L, `已解决：#${rp.solved.floor} ${rp.solved.author?.name || ""}`, `Solved: #${rp.solved.floor} by ${rp.solved.author?.name || ""}`)}
        </button>
      )}

      <h2 className="fm-sub">{t(L, `${th.reply_count} 条回复`, `${th.reply_count} replies`)}</h2>
      {!rp ? <div className="pg-loading"><Spinner size={16} /></div> : (
        <ol className="fm-replies">
          {rp.items.map((r) => (
            <ReplyItem key={r.id} r={r} site={site} threadId={id} canSolve={canSolve} solvedId={th.solved_reply_id}
              onQuote={() => quoteReply(r)} onMention={() => mentionReply(r)}
              onJump={(qid) => { setJump(qid); loadReplies(page); }}
              onLike={() => act<{ liked: boolean; like_count: number }>("reply_like", { id: r.id, on: !r.liked },
                (d) => patchReply(r.id, { liked: d.liked, like_count: d.like_count }))}
              onSolve={() => act<{ thread: Thread }>("solve", { id, reply_id: th.solved_reply_id === r.id ? null : r.id }, (d) => {
                setTh((c) => (c ? { ...c, ...d.thread, html: c.html, body: c.body, attachments: c.attachments } : c));
                loadReplies(page);
              })}
              onDelete={() => setConfirmDel({ kind: "reply", id: r.id })}
              onReport={() => !needLogin() && setReport({ kind: "reply", id: r.id })}
              onSaved={(nr) => patchReply(r.id, nr)} />
          ))}
        </ol>
      )}
      {rp && pages > 1 && (
        <div className="fm-pager">
          <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t(L, "上一页", "Previous")}</Button>
          <span className="fm-faint">{t(L, `第 ${page} / ${pages} 页`, `Page ${page} of ${pages}`)}</span>
          <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>{t(L, "下一页", "Next")}</Button>
        </div>
      )}

      <div className="fm-composer" ref={composer}>
        {th.locked && !acct.user?.is_admin ? (
          <div className="fm-faint fm-note">{t(L, "这个帖子已锁定，不能再回复。", "This post is locked; no new replies.")}</div>
        ) : th.status !== "published" ? null : !acct.loggedIn ? (
          <LoginBox acct={acct} why={t(L, "登录社区账号后才能回复：", "Sign in to your community account to reply:")} />
        ) : (
          <>
            {quote && (
              <div className="fm-quote-chip">
                <Quote size={12} />{t(L, `引用 #${quote.floor} ${quote.author?.name || ""}`, `Quoting #${quote.floor} ${quote.author?.name || ""}`)}
                <IconButton size="sm" icon={<X />} label={t(L, "不引用了", "Remove quote")} onClick={() => setQuote(null)} />
              </div>
            )}
            <ForumEditor value={draft} onChange={setDraft} maxLength={10000} rows={4} site={site} threadId={id}
              placeholder={t(L, "写回复…（Ctrl+Enter 发送）", "Write a reply… (Ctrl+Enter to send)")} onSubmit={send} disabled={sending} />
            <ForumErr err={sendErr} />
            <div className="fm-actions">
              <Button size="sm" variant="primary" disabled={sending || !draft.trim()} onClick={send}>
                {sending && <Spinner size={12} />}{t(L, "回复", "Reply")}
              </Button>
            </div>
          </>
        )}
      </div>

      <ReportDialog target={report} onClose={() => setReport(null)} />
      <Modal open={!!confirmDel} onClose={() => setConfirmDel(null)} width={400}
        title={confirmDel?.kind === "thread" ? t(L, "删除这个帖子？", "Delete this post?") : t(L, "删除这条回复？", "Delete this reply?")}
        footer={<>
          <Button size="sm" variant="ghost" onClick={() => setConfirmDel(null)}>{t(L, "取消", "Cancel")}</Button>
          <Button size="sm" variant="danger" onClick={doDelete}>{t(L, "删除", "Delete")}</Button>
        </>}>
        <p className="pg-confirm">
          {confirmDel?.kind === "thread"
            ? t(L, "帖子和里面的图片、附件会一起删除，不能恢复。", "The post and its images and attachments are deleted permanently.")
            : t(L, "楼层会保留，显示「已删除」，不能恢复。", "The floor stays and shows as deleted. This can't be undone.")}
        </p>
      </Modal>
    </>
  );
}

function ReplyItem({ r, site, threadId, canSolve, solvedId, onQuote, onMention, onJump, onLike, onSolve, onDelete, onReport, onSaved }: {
  r: Reply; site: string; threadId: number; canSolve: boolean; solvedId: number | null;
  onQuote: () => void; onMention: () => void; onJump: (id: number) => void; onLike: () => void; onSolve: () => void;
  onDelete: () => void; onReport: () => void; onSaved: (r: Reply) => void;
}) {
  const L = useLang();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(r.body);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ForumError | null>(null);
  const gone = r.status !== "published";
  const solved = solvedId === r.id;
  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      const d = await forum<{ reply: Reply }>("reply_edit", { id: r.id, body: text });
      onSaved(d.reply);
      setEditing(false);
    } catch (e) {
      setErr(e as ForumError);
    } finally {
      setBusy(false);
    }
  };
  const menu: MenuItem[] = [
    ...(canSolve ? [{ key: "solve", icon: <CheckCircle2 />, label: solved ? t(L, "取消已解决", "Unmark solution") : t(L, "标为已解决", "Mark as solution"), onSelect: onSolve }] : []),
    ...(r.can_edit ? [
      { key: "edit", icon: <Pencil />, label: t(L, "编辑", "Edit"), onSelect: () => { setText(r.body); setEditing(true); } },
      { key: "del", icon: <Trash2 />, label: t(L, "删除", "Delete"), danger: true, onSelect: onDelete },
    ] : []),
    ...(canSolve || r.can_edit ? [{ key: "sep", label: "", separator: true }] : []),
    { key: "report", icon: <Flag />, label: t(L, "举报", "Report"), onSelect: onReport },
  ];
  return (
    <li id={`fr-${r.id}`} className={cx("fm-reply", solved && "is-solved", gone && "is-gone")}>
      <div className="fm-reply-head">
        {gone ? <span className="fm-faint">{r.status === "removed" ? t(L, "已被管理员移除", "Removed by an admin") : t(L, "已删除", "Deleted")}</span>
          : <Who a={r.author} site={site} at={r.created_at} edited={r.edited_at} />}
        {solved && <span className="pg-tag fm-solved"><CheckCircle2 size={10} />{t(L, "已解决", "Solution")}</span>}
        <span className="fm-gap" />
        <span className="fm-floor">#{r.floor}</span>
      </div>
      {!gone && r.quote && (
        <button className="fm-quote" onClick={() => onJump(r.quote!.id)}>
          <span className="fm-faint">#{r.quote.floor} {r.quote.author?.name || t(L, "已删除", "Deleted")}</span>
          <span className="fm-quote-text">{r.quote.excerpt || t(L, "（已删除）", "(deleted)")}</span>
        </button>
      )}
      {!gone && (editing ? (
        <div className="fm-form">
          <ForumEditor value={text} onChange={setText} maxLength={10000} rows={4} site={site} threadId={threadId} autoFocus onSubmit={save} />
          <ForumErr err={err} />
          <div className="fm-actions">
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>{t(L, "取消", "Cancel")}</Button>
            <Button size="sm" variant="primary" disabled={busy || !text.trim()} onClick={save}>{busy && <Spinner size={12} />}{t(L, "保存", "Save")}</Button>
          </div>
        </div>
      ) : <HtmlBody html={r.html} site={site} />)}
      {!gone && !editing && (
        <div className="fm-reply-acts">
          <Button size="sm" variant="ghost" className={cx(r.liked && "fm-on")} onClick={onLike}><Heart size={12} />{r.like_count || ""}</Button>
          <Button size="sm" variant="ghost" onClick={onQuote}><Quote size={12} />{t(L, "引用", "Quote")}</Button>
          <Button size="sm" variant="ghost" onClick={onMention}><AtSign size={12} />{t(L, "回复", "Reply")}</Button>
          <span className="fm-gap" />
          <MenuButton placement="bottom-end" items={menu} trigger={({ onClick, ref }) => (
            <span ref={ref}><IconButton size="sm" icon={<MoreHorizontal />} label={t(L, "更多", "More")} onClick={onClick} /></span>
          )} />
        </div>
      )}
    </li>
  );
}

function ReportDialog({ target, onClose }: { target: { kind: "thread" | "reply"; id: number } | null; onClose: () => void }) {
  const L = useLang();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => setReason(""), [target]);
  const submit = async () => {
    if (!target) return;
    setBusy(true);
    try {
      await forum(target.kind === "thread" ? "report" : "reply_report", { id: target.id, reason });
      pushToast(t(L, "已举报，管理员会处理", "Reported. An admin will review it."), "ok");
      onClose();
    } catch (e) {
      pushToast((e as ForumError).message, "error");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open={!!target} onClose={onClose} width={420} title={t(L, "举报", "Report")}
      footer={<>
        <Button size="sm" variant="ghost" onClick={onClose}>{t(L, "取消", "Cancel")}</Button>
        <Button size="sm" variant="primary" disabled={busy} onClick={submit}>{busy && <Spinner size={12} />}{t(L, "举报", "Report")}</Button>
      </>}>
      <TextArea value={reason} rows={3} maxLength={500} autoFocus onChange={(e) => setReason(e.target.value)}
        placeholder={t(L, "原因（可选）：广告、骚扰、违法内容…", "Reason (optional): spam, harassment, illegal content…")} />
    </Modal>
  );
}
