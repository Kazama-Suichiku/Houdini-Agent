// 「社区」面板共用的小部件：正文 html、作者行、登录框、帖子标记、返回按钮。
import { useMemo } from "react";
import { ArrowLeft, CheckCircle2, Lock, Pin, Sparkles } from "lucide-react";
import { t, useLang } from "../../hooks";
import { rpc } from "../dialogs/rpc";
import { CommunityAvatar, CommunityLogin, type CommunityAccount } from "./account";
import { asUser, cleanHtml, inAppTarget, refreshUnread, relTime, useForumNav, type Thread } from "./forumApi";
import { openLink } from "../markdown/links";

export const DEFAULT_SITE = "https://houdini-agent.com";
export const useSite = (acct: CommunityAccount) => (acct.site || DEFAULT_SITE).replace(/\/+$/, "");
export const openUrl = (u: string) => rpc("openExternalUrl", u).catch(() => undefined);

/* ---------------- 共用小部件 ---------------- */

/** 帖子 / 回复正文：服务端渲染的 html 再过一遍白名单；站内帖子 / 主页链接在面板里打开，其它链接用系统浏览器 */
export function HtmlBody({ html, site }: { html: string; site: string }) {
  const go = useForumNav((s) => s.go);
  const clean = useMemo(() => cleanHtml(html, site), [html, site]);
  return (
    <div className="md md-compact fm-html" dangerouslySetInnerHTML={{ __html: clean }}
      onClick={(e) => {
        const a = (e.target as HTMLElement).closest("a");
        if (!a) return;
        e.preventDefault();
        const h = a.getAttribute("href");
        if (!h) return;
        const s = inAppTarget(h, site);
        if (s) go(s);
        else openLink(h);
      }} />
  );
}

export function Who({ a, site, at, edited }: { a: { id: number | null; name: string; avatar: string } | null; site: string; at?: number; edited?: number | null }) {
  const L = useLang();
  const go = useForumNav((s) => s.go);
  return (
    <span className="fm-who">
      <CommunityAvatar user={asUser(site, a)} className="fm-avatar" />
      {a?.id ? <button className="fm-name" onClick={() => go({ name: "user", id: a.id as number })}>{a.name}</button>
        : <span className="fm-name is-gone">{a?.name || t(L, "已删除", "Deleted")}</span>}
      {at ? <span className="fm-faint" title={new Date(at * 1000).toLocaleString()}>{relTime(at, L)}</span> : null}
      {edited ? <span className="fm-faint">· {t(L, "已编辑", "edited")}</span> : null}
    </span>
  );
}

export function LoginBox({ acct, why }: { acct: CommunityAccount; why: string }) {
  return (
    <div className="cm-login-box fm-login">
      <div className="fm-faint">{why}</div>
      <CommunityLogin compact account={acct} />
    </div>
  );
}

export function Back({ label }: { label?: string }) {
  const L = useLang();
  const back = useForumNav((s) => s.back);
  return <button className="pg-back" onClick={() => { back(); refreshUnread(); }}><ArrowLeft />{label || t(L, "返回", "Back")}</button>;
}

export function ThreadFlags({ it }: { it: Thread }) {
  const L = useLang();
  return (
    <>
      {it.pinned && <span className="pg-tag is-accent"><Pin size={10} />{t(L, "置顶", "Pinned")}</span>}
      {it.featured && <span className="pg-tag is-accent"><Sparkles size={10} />{t(L, "精华", "Featured")}</span>}
      {it.solved && <span className="pg-tag fm-solved"><CheckCircle2 size={10} />{t(L, "已解决", "Solved")}</span>}
      {it.locked && <span className="pg-tag"><Lock size={10} />{t(L, "已锁定", "Locked")}</span>}
      {it.status === "removed" && <span className="pg-tag fm-removed">{t(L, "已被移除", "Removed")}</span>}
    </>
  );
}

