// 社区账号：登录状态钩子 + 邮箱验证码 / GitHub 登录表单（设置页和聊天里的发布卡共用）。
import { useEffect, useState } from "react";
import { Github, Mail } from "lucide-react";
import { Button, Spinner, cx, pushToast } from "../ui";
import { t, useLang, useSignal } from "../../hooks";
import { rpc, useRpc } from "../dialogs/rpc";
import { TextInput } from "../dialogs/kit";

export interface CommunityQuota {
  plan: "free" | "member"; plan_until: number; unlimited: boolean;
  storage: { used: number; limit: number; extra: number; timed: { bytes: number; expires_at: number }[] };
  download: { used: number; limit: number; credit: number; resets_at: number };
}
/** 空间上限里的加购部分：限时空间（写最早到期日）和永久空间；都没有时返回空串 */
export function storageExtraText(q: CommunityQuota, L: "zh" | "en"): string {
  const timed = q.storage.timed || [];
  const tb = timed.reduce((n, g) => n + g.bytes, 0);
  const gb = (n: number) => `${(n / 1024 / 1024 / 1024).toFixed(1)} GB`;
  const parts: string[] = [];
  if (tb) {
    const d = new Date(timed[0].expires_at * 1000).toLocaleDateString();
    const first = timed.length > 1;
    parts.push(L === "zh" ? `加购 ${gb(tb)}（${first ? "最早 " : ""}${d} 到期）` : `${gb(tb)} extra (${first ? "first " : ""}expires ${d})`);
  }
  if (q.storage.extra) parts.push(L === "zh" ? `永久加空间 ${gb(q.storage.extra)}` : `${gb(q.storage.extra)} permanent extra`);
  return parts.length ? (L === "zh" ? "含" : "includes ") + parts.join(L === "zh" ? "、" : ", ") : "";
}

export interface CommunityUser {
  id?: number; name?: string; avatar?: string; github?: string; email?: string; avatar_custom?: boolean; is_admin?: boolean;
  quota?: CommunityQuota;
}
export interface CommunityAccount {
  loggedIn: boolean; user: CommunityUser; site: string; myPostsUrl: string; github: boolean; githubWaiting: boolean;
}

const EMPTY: CommunityAccount = { loggedIn: false, user: {}, site: "", myPostsUrl: "", github: true, githubWaiting: false };

let refreshed = false;

/** 本地登录状态（随 communityAccountChanged 刷新）；首次使用时后台向服务器校验一次 token。 */
export function useCommunityAccount(): CommunityAccount {
  const { data } = useRpc<CommunityAccount>("communityAccount", [], EMPTY, { signals: ["communityAccountChanged"] });
  useEffect(() => {
    if (!refreshed) {
      refreshed = true;
      rpc("communityRefresh").catch(() => undefined);
    }
  }, []);
  return data || EMPTY;
}

type Ev = { kind: string; ok?: boolean; error?: string; email?: string; user?: CommunityUser; created?: boolean };

/** 头像：图片加载失败（或没有）时显示昵称首字。 */
export function CommunityAvatar({ user, className }: { user?: CommunityUser; className?: string }) {
  const [broken, setBroken] = useState(false);
  useEffect(() => setBroken(false), [user?.avatar]);
  const glyph = (Array.from((user?.name || "?").trim())[0] || "?").toUpperCase();
  return user?.avatar && !broken
    ? <img className={className} src={user.avatar} alt="" referrerPolicy="no-referrer" onError={() => setBroken(true)} />
    : <span className={className}>{glyph}</span>;
}

/** 社区操作结果事件（JSON 字符串 → 对象）。 */
export function useCommunityEvent(fn: (ev: Ev) => void) {
  useSignal("communityEvent", (js: string) => {
    try {
      fn(JSON.parse(js));
    } catch {
      /* ignore */
    }
  });
}

export function CommunityLogin({ compact, account }: { compact?: boolean; account: CommunityAccount }) {
  const L = useLang();
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState<"" | "send" | "verify">("");
  const [err, setErr] = useState("");
  const [cool, setCool] = useState(0);

  useEffect(() => {
    if (cool <= 0) return;
    const h = window.setTimeout(() => setCool((c) => c - 1), 1000);
    return () => window.clearTimeout(h);
  }, [cool]);

  useCommunityEvent((ev) => {
    if (ev.kind === "email_sent") {
      setBusy("");
      if (ev.ok) {
        setSent(true);
        setCool(60);
        setErr("");
      } else setErr(ev.error || "");
    } else if (ev.kind === "login") {
      setBusy("");
      if (ev.ok) {
        setCode("");
        setSent(false);
        setErr("");
      } else if (ev.error) setErr(ev.error);
    }
  });

  const send = () => {
    const e = email.trim();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(e)) {
      setErr(t(L, "请输入有效的邮箱地址", "Enter a valid email address"));
      return;
    }
    setErr("");
    setBusy("send");
    rpc("communityEmailStart", e).catch(() => setBusy(""));
  };
  const verify = () => {
    if (!code.trim()) {
      setErr(t(L, "请输入邮件里的 6 位验证码", "Enter the 6-digit code from the email"));
      return;
    }
    setErr("");
    setBusy("verify");
    rpc("communityEmailVerify", email.trim(), code.trim()).catch(() => setBusy(""));
  };
  const github = () => {
    setErr("");
    rpc("communityGithubLogin").catch(() => pushToast(t(L, "无法打开浏览器", "Couldn't open the browser"), "error"));
  };

  return (
    <div className={cx("cm-login", compact && "is-compact")}>
      <div className="cm-login-row">
        <TextInput type="email" value={email} placeholder={t(L, "邮箱", "Email")} disabled={sent && busy === "verify"}
          onChange={(e) => setEmail(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && !e.nativeEvent.isComposing && (sent ? verify() : send())} />
        <Button size="sm" variant={sent ? "ghost" : "secondary"} disabled={!!busy || cool > 0} onClick={send}>
          {busy === "send" ? <Spinner size={12} /> : <Mail size={13} />}
          {cool > 0 ? t(L, `重新发送 ${cool}s`, `Resend in ${cool}s`) : sent ? t(L, "重新发送", "Resend") : t(L, "发送验证码", "Send code")}
        </Button>
      </div>
      {sent && (
        <div className="cm-login-row">
          <TextInput value={code} inputMode="numeric" maxLength={6} placeholder={t(L, "6 位验证码", "6-digit code")} autoFocus
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
            onKeyDown={(e) => e.key === "Enter" && !e.nativeEvent.isComposing && verify()} />
          <Button size="sm" variant="primary" disabled={!!busy} onClick={verify}>
            {busy === "verify" && <Spinner size={12} />}{t(L, "登录 / 注册", "Sign in / sign up")}
          </Button>
        </div>
      )}
      {account.github && (
        <div className="cm-login-alt">
          <span className="cm-faint">{t(L, "或", "or")}</span>
          {account.githubWaiting ? (
            <>
              <span className="cm-faint"><Spinner size={11} /> {t(L, "在浏览器里完成 GitHub 授权…", "Finish the GitHub sign-in in your browser…")}</span>
              <Button size="sm" variant="ghost" onClick={() => rpc("communityGithubCancel").catch(() => undefined)}>{t(L, "取消", "Cancel")}</Button>
            </>
          ) : (
            <Button size="sm" variant="secondary" onClick={github}><Github size={13} />{t(L, "用 GitHub 登录 / 注册", "Continue with GitHub")}</Button>
          )}
        </div>
      )}
      {err && <div className="cm-err" role="alert">{err}</div>}
    </div>
  );
}
