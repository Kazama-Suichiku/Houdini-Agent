// 聊天里的发帖确认卡（block kind = community_thread，Python 侧 community_draft_thread 工具 + ui/mixins/community_mixin.py）。
// Agent 起草的分区 / 标题 / 正文 / 标签 / 图片 / 附件，用户可以先改；点「发帖」后才上传图片和附件并发出。
import { memo, useEffect, useState } from "react";
import { Check, ExternalLink, MessageSquarePlus, Paperclip, Send, Square, X } from "lucide-react";
import type { Block } from "../../types";
import { Button, IconButton, Spinner, cx } from "../ui";
import { TextArea, TextInput } from "../dialogs/kit";
import { t, useLang } from "../../hooks";
import { rpc } from "../dialogs/rpc";
import { useMainView } from "../plugins/view";
import { CommunityLogin, useCommunityAccount } from "./account";
import { fmtSize } from "./PublishCard";
import { CATS, catName, useForumNav } from "./forumApi";
import "./community.css";
import "./forum.css";

export const ThreadDraftCard = memo(function ThreadDraftCard({ block }: { block: Block }) {
  const L = useLang();
  const acct = useCommunityAccount();
  const state = String(block.state || "pending");
  const cid = String(block.cid || "");
  const images: { name: string; size: number; url: string }[] = block.images || [];
  const files: { name: string; size: number }[] = block.attachments || [];
  const [category, setCategory] = useState(String(block.category || "question"));
  const [title, setTitle] = useState(String(block.title || ""));
  const [body, setBody] = useState(String(block.body || ""));
  const [tags, setTags] = useState(((block.tags || []) as string[]).join(", "));
  const [keepImg, setKeepImg] = useState<number[]>(images.map((_, i) => i));
  const [keepFile, setKeepFile] = useState<number[]>(files.map((_, i) => i));
  const [localErr, setLocalErr] = useState("");
  useEffect(() => setLocalErr(""), [category, title, body, tags]);

  if (state === "cancelled" || state === "expired") {
    return (
      <div className="tr-resolved-line">
        {state === "cancelled" ? <X size={13} /> : <Square size={11} />}
        <span>{state === "cancelled" ? t(L, "已取消发帖", "Post cancelled") : t(L, "发帖卡已失效", "Post card expired")}</span>
        <span className="tr-faint">· {block.title}</span>
      </div>
    );
  }
  const done = state === "done";
  const uploading = state === "uploading";
  const editable = !done && !uploading;
  const tagList = tags.split(/[,，\s]+/).map((x) => x.trim().toLowerCase()).filter(Boolean);
  const post = () => {
    const tt = title.trim();
    if (tt.length < 5 || tt.length > 120) return setLocalErr(t(L, "标题需要 5–120 个字", "Titles are 5–120 characters"));
    if (!body.trim()) return setLocalErr(t(L, "正文不能为空", "The post can't be empty"));
    rpc("communityThreadPost", cid, JSON.stringify({ category, title: tt, body, tags: tagList, images: keepImg, attachments: keepFile }))
      .catch(() => undefined);
  };
  const openInPanel = () => {
    useForumNav.getState().go({ name: "thread", id: Number(block.thread_id) });
    useMainView.getState().openCommunity();
  };

  return (
    <div className={cx("tr-card cm-card", done && "is-done")}>
      <div className="tr-card-head">
        <MessageSquarePlus size={15} className="tr-accent" />
        <span className="tr-card-title">{t(L, "发到社区", "Post to the community")}</span>
        <span className="tr-card-sub">{catName(done ? String(block.category) : category, L)}</span>
        <span className="tr-card-right">
          {done ? <span className="tr-op-state is-kept"><Check size={12} />{t(L, "已发出", "Posted")}</span>
            : uploading ? <span className="tr-card-sub tr-mono">{Number(block.progress) || 0}%</span> : null}
        </span>
      </div>
      <div className="tr-card-body">
        {done ? (
          <div className="cm-done">
            <div className="fm-done-title">{block.title}</div>
            <a className="cm-link" href={block.thread_url} onClick={(e) => { e.preventDefault(); rpc("openExternalUrl", block.thread_url).catch(() => undefined); }}>
              <ExternalLink size={13} />{block.thread_url}
            </a>
            <div className="tr-card-actions">
              <span className="cm-faint cm-who">{t(L, "已公开，所有人都能看到。", "It's public now.")}</span>
              {block.thread_id ? <Button size="sm" variant="secondary" onClick={openInPanel}>{t(L, "在社区面板中查看", "Open in the Community panel")}</Button> : null}
            </div>
          </div>
        ) : (
          <div className="fm-card-form">
            <div className="fm-chips" role="radiogroup">
              {CATS.filter((c) => !c.admin).map((c) => (
                <button key={c.id} role="radio" aria-checked={category === c.id} disabled={!editable}
                  className={cx("fm-chip", category === c.id && "is-on")} onClick={() => setCategory(c.id)}>{L === "en" ? c.en : c.zh}</button>
              ))}
            </div>
            <TextInput value={title} maxLength={120} disabled={!editable} onChange={(e) => setTitle(e.target.value)}
              placeholder={t(L, "标题（5–120 字）", "Title (5–120 characters)")} />
            <TextArea value={body} maxLength={20000} disabled={!editable} onChange={(e) => setBody(e.target.value)} rows={8} />
            <TextInput value={tags} disabled={!editable} onChange={(e) => setTags(e.target.value)}
              placeholder={t(L, "标签（可选，逗号分开）", "Tags (optional, comma-separated)")} />
            {images.length > 0 && (
              <div className="fm-thumbs">
                {images.map((m, i) => keepImg.includes(i) && (
                  <div key={i} className="fm-thumb" title={`${m.name} · ${fmtSize(m.size)}`}>
                    <img src={m.url} alt="" />
                    {editable && <IconButton size="sm" icon={<X />} label={t(L, "不发这张图", "Leave this image out")} onClick={() => setKeepImg((k) => k.filter((x) => x !== i))} />}
                    <span className="fm-thumb-name">{m.name}</span>
                  </div>
                ))}
              </div>
            )}
            {files.length > 0 && keepFile.length > 0 && (
              <ul className="cm-files">
                {files.map((f, i) => keepFile.includes(i) && (
                  <li key={i}>
                    <Paperclip size={13} /><span className="tr-mono">{f.name}</span><span className="cm-faint">{fmtSize(f.size)}</span>
                    {editable && <IconButton size="sm" icon={<X />} label={t(L, "不附这个文件", "Leave this file out")} onClick={() => setKeepFile((k) => k.filter((x) => x !== i))} />}
                  </li>
                ))}
              </ul>
            )}
            <div className="cm-faint">
              {t(L, "发出即公开，所有人都能看到。图片和附件计入你的作品空间。发之前检查一下有没有不想公开的信息。",
                "Posts are public as soon as they're sent. Images and attachments count toward your storage. Check for anything you don't want public first.")}
            </div>
          </div>
        )}

        {uploading && (
          <div className="cm-progress">
            <div className="tr-meshy-stage"><span className="shimmer-text">{block.stage || "…"}</span></div>
            <div className="tr-progress"><span style={{ width: `${Math.max(2, Math.min(100, Number(block.progress) || 0))}%` }} /></div>
          </div>
        )}
        {(localErr || (block.error && !uploading && !done)) && <div className="cm-err" role="alert">{localErr || block.error}</div>}

        {!done && !uploading && !acct.loggedIn && (
          <div className="cm-login-box">
            <div className="cm-faint">{t(L, "登录社区账号后才能发帖：", "Sign in to your community account to post:")}</div>
            <CommunityLogin compact account={acct} />
          </div>
        )}

        {!done && (
          <div className="tr-card-actions">
            {acct.loggedIn && !uploading && <span className="cm-faint cm-who">{t(L, "以", "As")} {acct.user?.name || "?"}</span>}
            <Button size="sm" variant="ghost" onClick={() => rpc("communityCancel", cid).catch(() => undefined)}>
              {uploading ? t(L, "停止上传", "Stop upload") : t(L, "取消", "Cancel")}
            </Button>
            {!uploading && (
              <Button size="sm" variant="primary" disabled={!acct.loggedIn} onClick={post}><Send size={13} />{t(L, "发帖", "Post")}</Button>
            )}
            {uploading && <Spinner size={13} />}
          </div>
        )}
      </div>
    </div>
  );
});
