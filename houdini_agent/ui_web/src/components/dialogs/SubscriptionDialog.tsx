// 订阅登录（ChatGPT / Claude / Google 反重力）：本机 CPA + OAuth（浏览器 / 设备码）。
// 状态全部来自 subscriptionStatus()，subscriptionChanged 时刷新。对应 QML SubscriptionDialog。
import { useEffect, useState } from "react";
import { Copy, ExternalLink, LogOut, ShieldCheck } from "lucide-react";
import { Button, Spinner } from "../ui";
import { useSignal } from "../../hooks";
import { t, useLang } from "../../hooks";
import { Badge, Modal, Progress } from "./kit";
import { rpc, rpcSafe } from "./rpc";

interface SubStatus {
  kind?: string; title?: string; busy?: boolean; phase?: string; progress?: number; message?: string;
  loginUrl?: string; deviceUrl?: string; deviceCode?: string; installed?: boolean; version?: string;
  accounts?: { email?: string; plan?: string; file?: string; expired?: boolean }[]; error?: string;
}

export function SubscriptionDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const lang = useLang();
  const [st, setSt] = useState<SubStatus>({});
  const refresh = () => rpcSafe<SubStatus>({}, "subscriptionStatus").then(setSt);
  useEffect(() => {
    if (!open) return;
    rpc("subscriptionDialogOpened").catch(() => {}).finally(refresh);
  }, [open]);
  useSignal("subscriptionChanged", () => open && refresh());
  if (!open) return null;

  const accounts = st.accounts || [];
  const loggedIn = accounts.some((a) => !a.expired);
  const expired = accounts.length > 0 && !loggedIn;
  const busy = !!st.busy;
  const showMsg = busy || (!loggedIn && !!st.message);
  const kind = st.kind || "codex";
  const brand = kind === "claude" ? "Claude" : kind === "antigravity" ? "Google" : "ChatGPT";
  return (
    <Modal open onClose={onClose} width={480} title={st.title || t(lang, "ChatGPT 订阅", "ChatGPT subscription")}
      subtitle={expired && !busy ? t(lang, "登录已失效，请重新登录。", "Your sign-in has expired. Sign in again.") : !loggedIn && !busy ? t(lang, "登录后即可使用订阅额度，无需 API key。", "Sign in to use your subscription quota — no API key needed.") : undefined}
      footer={(
        <>
          <div className="kit-foot-left">
            {st.version && <span className="kit-muted kit-mono">CPA {st.version}</span>}
          </div>
          {busy && <Button variant="ghost" onClick={() => rpc("subscriptionCancelLogin")}>{t(lang, "取消登录", "Cancel sign-in")}</Button>}
          {!loggedIn && !busy && kind === "codex" && (
            <Button variant="secondary" onClick={() => rpc("subscriptionLogin", true)}>{t(lang, "设备码登录", "Use device code")}</Button>
          )}
          {!loggedIn && !busy && (
            <Button variant="primary" onClick={() => rpc("subscriptionLogin", false)}>{t(lang, "浏览器登录", "Sign in with browser")}</Button>
          )}
          {(loggedIn || busy) && <Button variant={loggedIn && !busy ? "primary" : "ghost"} onClick={onClose}>{t(lang, "完成", "Done")}</Button>}
        </>
      )}>
      <div className="sub">
        <div className="kit-note is-warn">
          {kind === "claude"
            ? t(lang, "Anthropic 明确禁止在第三方工具里使用 Claude 订阅。", "Anthropic explicitly prohibits using Claude subscriptions in third-party tools. ")
            : kind === "antigravity"
              ? t(lang, "用 Google 账号通过反重力登录，不是 Google 为第三方工具提供的官方接入方式。", "Signing in through Antigravity with a Google account isn't an official way for third-party tools to use Google's models. ")
              : t(lang, "用 ChatGPT 订阅登录，不是 OpenAI 为第三方工具提供的官方接入方式。", "Signing in with a ChatGPT subscription isn't an official way for third-party tools to use OpenAI's models. ")}
          {t(lang, "账号可能被限流、停用或封禁，由此造成的后果和损失（包括已付的订阅费）由你自行承担。需要稳定使用，请改用 API Key。",
            "Your account may be rate-limited, suspended or banned, and you bear any consequences and losses, including subscription fees already paid. For reliable use, use an API key instead.")}
        </div>
        {accounts.length > 0 && (
          <div className="kit-list">
            {accounts.map((a) => (
              <div key={a.file || a.email} className="kit-item">
                <span className="sub-avatar"><ShieldCheck size={15} /></span>
                <div className="kit-item-main">
                  <div className="kit-item-title"><span>{a.email || t(lang, `${brand} 账号`, `${brand} account`)}</span></div>
                  {a.plan && <div className="kit-item-meta">{a.plan}</div>}
                </div>
                {a.expired ? <Badge tone="warn">{t(lang, "登录已失效", "Sign-in expired")}</Badge> : <Badge tone="ok">{t(lang, "已登录", "Signed in")}</Badge>}
                {!busy && (
                  <Button size="sm" variant="ghost" onClick={() => rpc("subscriptionLogout", a.file || "")}>
                    <LogOut size={13} />{t(lang, "退出登录", "Sign out")}
                  </Button>
                )}
              </div>
            ))}
          </div>
        )}
        {showMsg && (
          <div className="sub-msg">
            <div className="sub-msg-line">
              {busy && <Spinner size={13} />}
              <span>{st.message}</span>
            </div>
            {busy && st.phase === "install" && <Progress value={(st.progress || 0) / 100} />}
            {!!st.deviceCode && (
              <div className="sub-code">
                <span className="sub-code-val">{st.deviceCode}</span>
                <Button size="sm" variant="secondary" onClick={() => rpc("copyToClipboard", st.deviceCode)}><Copy size={13} />{t(lang, "复制", "Copy")}</Button>
                <Button size="sm" variant="secondary" onClick={() => rpc("openExternalUrl", st.deviceUrl)}><ExternalLink size={13} />{t(lang, "打开页面", "Open page")}</Button>
              </div>
            )}
            {!!st.loginUrl && (
              <div className="sub-fallback">
                <span className="kit-muted">{t(lang, "浏览器没有打开？", "Browser didn't open?")}</span>
                <button className="kit-link" onClick={() => rpc("copyToClipboard", st.loginUrl)}>{t(lang, "复制登录链接", "Copy sign-in link")}</button>
                <button className="kit-link" onClick={() => rpc("openExternalUrl", st.loginUrl)}>{t(lang, "再次打开", "Open again")}</button>
              </div>
            )}
          </div>
        )}
        {loggedIn && !busy && st.message && <div className="kit-muted sub-foot-msg">{st.message}</div>}
        {loggedIn && !busy && (
          <button className="kit-link" onClick={() => rpc("subscriptionRefreshModels")}>{t(lang, "刷新订阅可用模型", "Refresh subscription models")}</button>
        )}
      </div>
    </Modal>
  );
}
