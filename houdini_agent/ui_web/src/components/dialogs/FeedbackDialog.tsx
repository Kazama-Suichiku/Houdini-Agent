// 发送反馈（帮助 → 发送反馈…）：描述 + 诊断信息 + 最近日志 +（可选）当前会话记录，
// 由后端 sendFeedback 打包 POST 到 houdini-agent.com/api/feedback；失败时报告存到本机诊断目录。
import { useEffect, useState } from "react";
import { t, useLang, useSignal } from "../../hooks";
import { Button } from "../ui";
import { Modal } from "./kit";
import { rpc } from "./rpc";

export function FeedbackDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const lang = useLang();
  const [text, setText] = useState("");
  const [withChat, setWithChat] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => { if (open) { setSending(false); setError(""); } }, [open]);

  useSignal("feedbackResult", (ok: boolean, msg: string) => {
    if (!sending) return;
    setSending(false);
    if (ok) {
      setText("");
      onClose();
    } else {
      setError(msg);
    }
  });

  if (!open) return null;
  const send = () => {
    if (!text.trim() || sending) return;
    setError("");
    setSending(true);
    rpc("sendFeedback", text.trim(), withChat).catch((e) => { setSending(false); setError(String(e)); });
  };
  return (
    <Modal open onClose={() => !sending && onClose()} width={540} title={t(lang, "发送反馈", "Send feedback")}
      subtitle={t(lang, "报告错误、提出建议，或分享你觉得好用的地方。", "Report a bug, suggest an improvement, or tell us what works well.")}
      footer={<>
        <Button variant="secondary" disabled={sending} onClick={onClose}>{t(lang, "取消", "Cancel")}</Button>
        <Button variant="primary" disabled={!text.trim() || sending} onClick={send}>
          {sending ? t(lang, "发送中…", "Sending…") : t(lang, "发送", "Send")}
        </Button>
      </>}>
      <textarea className="kit-textarea fb-text" autoFocus value={text} disabled={sending}
        placeholder={t(lang, "例如：“场景面板改了滑杆后，Houdini 里的参数没变。”", "e.g. “After moving a scene-panel slider, the parameter in Houdini didn't change.”")}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter") send(); }} />
      <label className="fb-check">
        <input type="checkbox" checked={withChat} disabled={sending} onChange={(e) => setWithChat(e.target.checked)} />
        {t(lang, "附上当前会话的对话记录", "Include this conversation")}
      </label>
      <p className="kit-muted fb-note">
        {withChat
          ? t(lang, "报告会包含你的描述、当前会话的对话记录（图片不会上传）、版本与系统信息、最近的日志和一天内的卡顿记录，发送到 houdini-agent.com，只用于排查问题和改进 Houdini Agent。",
            "The report includes your description, this conversation (images are left out), version and system info, recent logs and any freeze report from the last day. It is sent to houdini-agent.com and used only to debug problems and improve Houdini Agent.")
          : t(lang, "报告会包含你的描述、版本与系统信息、最近的日志和一天内的卡顿记录，发送到 houdini-agent.com，只用于排查问题和改进 Houdini Agent。",
            "The report includes your description, version and system info, recent logs and any freeze report from the last day. It is sent to houdini-agent.com and used only to debug problems and improve Houdini Agent.")}
      </p>
      {error && <div className="kit-note fb-error">{error}</div>}
    </Modal>
  );
}
