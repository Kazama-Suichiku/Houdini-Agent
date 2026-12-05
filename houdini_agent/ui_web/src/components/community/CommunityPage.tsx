// 设置 → 社区账号：邮箱验证码 / GitHub 登录、改昵称、退出、打开网站上的「我的作品」。
import { useEffect, useState } from "react";
import { ExternalLink, LogOut, Pencil } from "lucide-react";
import { Button, Spinner, pushToast } from "../ui";
import { t, useLang } from "../../hooks";
import { rpc } from "../dialogs/rpc";
import { Badge, Row, Section, TextInput } from "../dialogs/kit";
import { CommunityLogin, useCommunityAccount, useCommunityEvent } from "./account";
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
            <Row label={t(L, "已登录", "Signed in")} desc={acct.user?.github ? `GitHub · ${acct.user.github}` : undefined}>
              <span className="cm-user">
                {acct.user?.avatar ? <img src={acct.user.avatar} alt="" /> : <span className="cm-avatar">{(acct.user?.name || "?").slice(0, 1).toUpperCase()}</span>}
                <b>{acct.user?.name || "?"}</b>
                {Number(acct.user?.approved_posts) > 0 && <Badge tone="ok">{t(L, `已通过 ${acct.user?.approved_posts} 个作品`, `${acct.user?.approved_posts} approved`)}</Badge>}
              </span>
            </Row>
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
            <Row label={t(L, "我的作品", "My posts")} desc={t(L, "在网站上查看你发布的作品、审核状态和反馈。", "See your posts, review status and feedback on the website.")}>
              <Button size="sm" variant="secondary" onClick={() => rpc("communityOpenMyPosts").catch(() => undefined)}><ExternalLink size={13} />{t(L, "打开网站", "Open website")}</Button>
            </Row>
            <Row label={t(L, "退出登录", "Sign out")} desc={t(L, "这台电脑上的社区登录会被清除。", "Removes the community sign-in from this computer.")}>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => { setBusy(true); rpc("communityLogout").catch(() => setBusy(false)); }}>
                <LogOut size={13} />{t(L, "退出", "Sign out")}
              </Button>
            </Row>
          </>
        ) : (
          <Row stack label={t(L, "登录", "Sign in")} desc={t(L, "用邮箱验证码或 GitHub 登录；同一邮箱的两种登录是同一个账号。", "Use an email code or GitHub; both sign-ins with the same email are one account.")}>
            <CommunityLogin account={acct} />
          </Row>
        )}
      </Section>
    </>
  );
}
