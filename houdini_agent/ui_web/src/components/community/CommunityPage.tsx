// 设置 → 社区账号：邮箱验证码 / GitHub 登录、改昵称、退出、打开网站上的「我的作品」。
import { useEffect, useState } from "react";
import { ExternalLink, LogOut, Pencil } from "lucide-react";
import { Button, Spinner, pushToast } from "../ui";
import { t, useLang } from "../../hooks";
import { rpc } from "../dialogs/rpc";
import { Row, Section, TextInput } from "../dialogs/kit";
import { CommunityAvatar, CommunityLogin, storageExtraText, useCommunityAccount, useCommunityEvent } from "./account";
import { fmtSize } from "./PublishCard";
import type { CommunityQuota } from "./account";

function quotaText(q: CommunityQuota, L: "zh" | "en"): string {
  if (q.unlimited) return t(L, "管理员账号不受空间和下载额度限制。", "Admin accounts have no storage or download limits.");
  const date = new Date(q.download.resets_at * 1000);
  const md = `${date.getMonth() + 1}/${date.getDate()}`;
  const plan = q.plan === "member"
    ? t(L, "会员" + (q.plan_until ? `（${new Date(q.plan_until * 1000).toLocaleDateString()} 到期）` : ""), "Member" + (q.plan_until ? ` (until ${new Date(q.plan_until * 1000).toLocaleDateString()})` : ""))
    : t(L, "免费账号", "Free account");
  return [
    plan,
    t(L, `作品空间 ${fmtSize(q.storage.used)} / ${fmtSize(q.storage.limit)}`, `Post storage ${fmtSize(q.storage.used)} of ${fmtSize(q.storage.limit)}`)
      + (storageExtraText(q, L) ? (L === "zh" ? `（${storageExtraText(q, L)}）` : ` (${storageExtraText(q, L)})`) : ""),
    t(L, `本月下载 ${fmtSize(q.download.used)} / ${fmtSize(q.download.limit)}（${md} 重置）`, `Downloads this month ${fmtSize(q.download.used)} of ${fmtSize(q.download.limit)} (resets ${md})`),
    q.download.credit ? t(L, `流量包余额 ${fmtSize(q.download.credit)}`, `${fmtSize(q.download.credit)} in download packs`) : "",
  ].filter(Boolean).join("  ·  ");
}
import "./community.css";

export function CommunityPage() {
  const L = useLang();
  const acct = useCommunityAccount();
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => setName(acct.user?.name || ""), [acct.user?.name]);

  useCommunityEvent((ev) => {
    if (ev.kind === "renamed") {
      setBusy(false);
      if (ev.ok) {
        setEditing(false);
        pushToast(t(L, "昵称已更新", "Nickname updated"), "ok");
      } else pushToast(ev.error || t(L, "修改失败", "Couldn't update"), "error");
    } else if (ev.kind === "logout") {
      setBusy(false);
    }
  });

  const save = () => {
    const n = name.trim();
    if (n.length < 2 || n.length > 32) {
      pushToast(t(L, "昵称需要 2–32 个字符", "Nicknames are 2–32 characters"), "error");
      return;
    }
    setBusy(true);
    rpc("communityRename", n).catch(() => setBusy(false));
  };

  return (
    <>
      <Section title={t(L, "社区账号", "Community account")}>
        <p className="cm-intro">
          {t(L, "把你用 Agent 做的工具发布到 houdini-agent.com 社区：Agent 写好介绍页、附上工程文件，发布前你在聊天里的确认卡上预览并确认。",
            "Publish the tools you build with the agent to the houdini-agent.com community: the agent writes the page and attaches the project files; you preview and confirm on a card in the chat first.")}
        </p>
        {acct.loggedIn ? (
          <>
            <Row label={t(L, "已登录", "Signed in")}
              desc={[acct.user?.email, acct.user?.github ? `GitHub · ${acct.user.github}` : ""].filter(Boolean).join("  ·  ") || undefined}>
              <span className="cm-user">
                <CommunityAvatar user={acct.user} className={acct.user?.avatar ? "" : "cm-avatar"} />
                <b>{acct.user?.name || "?"}</b>
              </span>
            </Row>
            {acct.user?.quota && (
              <Row label={t(L, "空间与下载", "Storage and downloads")} desc={quotaText(acct.user.quota, L)}>
                {!acct.user.quota.unlimited && (
                  <Button size="sm" variant="secondary" onClick={() => rpc("communityOpenBuy").catch(() => undefined)}>
                    <ExternalLink size={13} />{t(L, "升级 / 加购", "Upgrade / buy more")}
                  </Button>
                )}
              </Row>
            )}
            <Row label={t(L, "昵称", "Nickname")} desc={t(L, "显示在你的作品和评论上，2–32 个字符。", "Shown on your posts and comments, 2–32 characters.")}>
              {editing ? (
                <span className="cm-login-row">
                  <TextInput value={name} maxLength={32} autoFocus onChange={(e) => setName(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && !e.nativeEvent.isComposing && save()} />
                  <Button size="sm" variant="primary" disabled={busy} onClick={save}>{busy && <Spinner size={12} />}{t(L, "保存", "Save")}</Button>
                  <Button size="sm" variant="ghost" onClick={() => { setEditing(false); setName(acct.user?.name || ""); }}>{t(L, "取消", "Cancel")}</Button>
                </span>
              ) : (
                <Button size="sm" variant="secondary" onClick={() => setEditing(true)}><Pencil size={13} />{t(L, "修改", "Edit")}</Button>
              )}
            </Row>
            <Row label={t(L, "账号与作品", "Account and posts")}
              desc={t(L, "在网站上换头像、绑定 GitHub、查看你发布的作品，或注销账号。", "Change your avatar, link GitHub, see your posts, or delete your account on the website.")}>
              <Button size="sm" variant="secondary" onClick={() => rpc("communityOpenMyPosts").catch(() => undefined)}><ExternalLink size={13} />{t(L, "打开账号页", "Open account page")}</Button>
            </Row>
            <Row label={t(L, "退出登录", "Sign out")} desc={t(L, "这台电脑上的社区登录会被清除。", "Removes the community sign-in from this computer.")}>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => { setBusy(true); rpc("communityLogout").catch(() => setBusy(false)); }}>
                <LogOut size={13} />{t(L, "退出", "Sign out")}
              </Button>
            </Row>
          </>
        ) : (
          <Row stack label={t(L, "登录 / 注册", "Sign in / sign up")}
            desc={t(L, "不需要单独注册：第一次用邮箱验证码或 GitHub 登录就会创建账号。同一邮箱的两种登录是同一个账号。",
              "No separate sign-up: your account is created the first time you sign in with an email code or GitHub. Both sign-ins with the same email are one account.")}>
            <CommunityLogin account={acct} />
          </Row>
        )}
      </Section>
    </>
  );
}
