// 运行中发出的消息（对齐 Claude 桌面端）：
// - 未读：钉在对话末尾的用户气泡 + "已发送" 回执，可收回到输入框；
// - 已读：模型在某一步读到后，作为用户气泡固定在助手回复里读到它的位置（块 kind = "steer"）。
import { memo } from "react";
import { Undo2 } from "lucide-react";
import type { Block } from "../../types";
import { t, useLang } from "../../hooks";
import { useCtl } from "../../store";
import { IconButton } from "../ui";
import { act, useQuery } from "../sidebar/rpc";
import { copyText, fileUrl } from "../markdown/links";
import { openLightbox } from "./Lightbox";
import { Copy } from "lucide-react";

export interface SteerMsg { id: string; text: string; thumbs?: string[] }

function Thumbs({ srcs }: { srcs: string[] }) {
  if (!srcs.length) return null;
  return (
    <div className="msg-user-images">
      {srcs.map((s, i) => <img key={i} src={s} alt="" loading="lazy" decoding="async" data-lightbox="" onClick={() => openLightbox(srcs, i)} />)}
    </div>
  );
}

/** 已被模型读到的消息（助手回复里的一个块） */
export const SteerBubble = memo(function SteerBubble({ block }: { block: Block }) {
  const L = useLang();
  const text = String(block.text || "");
  const images: string[] = (Array.isArray(block.images) ? block.images : []).map((x: any) => fileUrl(String(x))).filter(Boolean);
  return (
    <div className="msg-user is-steer">
      <Thumbs srcs={images} />
      <div className="msg-user-bubble">{text}</div>
      <div className="msg-actions is-user">
        <IconButton size="sm" icon={<Copy />} label={t(L, "复制", "Copy")} onClick={() => copyText(text)} />
      </div>
    </div>
  );
});

/** 还没被读到的消息：对话末尾 */
export function PendingSteers() {
  const L = useLang();
  const running = !!useCtl<boolean>("running");
  const [items] = useQuery<SteerMsg[]>("pendingSteers", [], {
    initial: [], deps: [running], signals: ["queueChanged"], map: (r) => (Array.isArray(r) ? r : []),
  });
  if (!items.length) return null;
  return (
    <div className="tr-pending">
      {items.map((m) => (
        <div key={m.id} className="msg-user is-pending">
          <Thumbs srcs={m.thumbs || []} />
          <div className="msg-user-bubble">{m.text}</div>
          <div className="msg-receipt">
            <span>{t(L, "已发送 · 模型下一步读取", "Sent · read at the next step")}</span>
            <IconButton size="sm" icon={<Undo2 />} label={t(L, "收回到输入框", "Take back to the composer")}
              onClick={() => act("recallSteer", m.id)} />
          </div>
        </div>
      ))}
    </div>
  );
}
