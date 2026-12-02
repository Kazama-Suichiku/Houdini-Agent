// 排队消息（Ctrl+Enter）：贴在输入框顶部的托盘（对齐 Claude 桌面端）。
// 1 条：一行 + [立即发送][在输入框中编辑][移出队列]；多条：折叠成"N 条消息排队中 · 下一条：…"，
// 展开后可拖动排序、逐条操作、全部清除。本轮结束后按顺序逐条发送。
import { useEffect, useState } from "react";
import { ChevronDown, CornerDownLeft, GripVertical, MoreHorizontal, Pencil, X } from "lucide-react";
import { t } from "../../hooks";
import { Button, Dialog, MenuButton, Tooltip, cx, type MenuItem } from "../ui";
import { act } from "../sidebar/rpc";

type Lang = "zh" | "en";
export interface QueuedMsg { id: string; text: string; thumbs?: string[] }

function sendNowTip(lang: Lang, running: boolean) {
  return running
    ? t(lang, "立即发送：模型在下一步读到这条消息", "Send now: Claude reads it at its next step")
    : t(lang, "立即发送：以这条消息开始新的回复", "Send now: starts a new response with this message");
}

export function QueueBand({ lang, items, running }: { lang: Lang; items: QueuedMsg[]; running: boolean }) {
  const [open, setOpen] = useState(false);
  const [order, setOrder] = useState(items);
  const [dragId, setDragId] = useState<string | null>(null);
  const [askClear, setAskClear] = useState(false);
  useEffect(() => setOrder(items), [items]);
  useEffect(() => { if (items.length < 2) setOpen(false); }, [items.length]);
  if (!items.length) return null;

  const sendNow = (id: string) => act("sendQueuedNow", id);
  const edit = (id: string) => act("editQueuedPrompt", id);
  const remove = (id: string) => act("removeQueuedPrompt", id);

  if (items.length === 1) {
    const m = items[0];
    return (
      <div className="cp-band">
        <div className="cp-band-row is-single">
          {!!m.thumbs?.length && <img className="cp-band-thumb" src={m.thumbs[0]} alt="" />}
          <span className="cp-band-text" title={m.text}>{m.text}</span>
          <Tooltip label={sendNowTip(lang, running)}>
            <button className="cp-band-btn" aria-label={t(lang, "立即发送", "Send now")} onClick={() => sendNow(m.id)}><CornerDownLeft /></button>
          </Tooltip>
          <Tooltip label={t(lang, "在输入框中编辑", "Edit in composer")}>
            <button className="cp-band-btn" aria-label={t(lang, "在输入框中编辑", "Edit in composer")} onClick={() => edit(m.id)}><Pencil /></button>
          </Tooltip>
          <Tooltip label={t(lang, "移出队列", "Remove from queue")}>
            <button className="cp-band-btn" aria-label={t(lang, "移出队列", "Remove from queue")} onClick={() => remove(m.id)}><X /></button>
          </Tooltip>
        </div>
      </div>
    );
  }

  const menu = (id: string): MenuItem[] => [
    { key: "edit", label: t(lang, "在输入框中编辑", "Edit in composer"), icon: <Pencil />, onSelect: () => edit(id) },
    { key: "send", label: t(lang, "立即发送", "Send now"), icon: <CornerDownLeft />, onSelect: () => sendNow(id) },
    { key: "sep", label: "", separator: true },
    { key: "rm", label: t(lang, "移出队列", "Remove from queue"), icon: <X />, danger: true, onSelect: () => remove(id) },
  ];

  const drop = (targetId: string) => {
    if (!dragId || dragId === targetId) return;
    const to = order.findIndex((m) => m.id === targetId);
    const from = order.findIndex((m) => m.id === dragId);
    if (to < 0 || from < 0) return;
    const next = order.slice();
    const [moved] = next.splice(from, 1);
    next.splice(to, 0, moved);
    setOrder(next);
    act("moveQueuedPrompt", dragId, to);
  };

  return (
    <div className={cx("cp-band", open && "is-open")}>
      <div className="cp-band-head">
        <button className="cp-band-toggle" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          <span className="cp-band-count">{t(lang, `${items.length} 条消息排队中`, `${items.length} messages queued`)}</span>
          {!open && <span className="cp-band-next">{t(lang, "下一条：", "Next: ")}{items[0].text}</span>}
          <ChevronDown className="cp-band-chev" />
        </button>
        {open && (
          <Button size="sm" variant="ghost" onClick={() => setAskClear(true)}>{t(lang, "全部清除", "Clear all")}</Button>
        )}
      </div>
      {open && (
        <div className="cp-band-list" role="list">
          {order.map((m) => (
            <div key={m.id} role="listitem" className={cx("cp-band-row", dragId === m.id && "is-dragging")}
              draggable onDragStart={(e) => { setDragId(m.id); e.dataTransfer.effectAllowed = "move"; }}
              onDragEnd={() => setDragId(null)}
              onDragOver={(e) => { if (dragId) e.preventDefault(); }}
              onDrop={(e) => { e.preventDefault(); drop(m.id); setDragId(null); }}>
              <span className="cp-band-grip" aria-label={t(lang, "拖动排序", "Drag to reorder")}><GripVertical /></span>
              {!!m.thumbs?.length && <img className="cp-band-thumb" src={m.thumbs[0]} alt="" />}
              <span className="cp-band-text is-multi" title={m.text}>{m.text}</span>
              <Tooltip label={sendNowTip(lang, running)}>
                <button className="cp-band-btn" aria-label={t(lang, "立即发送", "Send now")} onClick={() => sendNow(m.id)}><CornerDownLeft /></button>
              </Tooltip>
              <MenuButton placement="top-end" items={menu(m.id)} trigger={({ onClick, ref, open: mo }) => (
                <button ref={ref} className={cx("cp-band-btn", "cp-band-more", mo && "is-open")}
                  aria-label={t(lang, "排队消息操作", "Queued message actions")} onClick={onClick}><MoreHorizontal /></button>
              )} />
            </div>
          ))}
        </div>
      )}
      <Dialog open={askClear} onClose={() => setAskClear(false)} width={420}
        title={t(lang, `清除 ${items.length} 条排队消息？`, `Clear ${items.length} queued messages?`)}
        footer={<>
          <Button variant="ghost" onClick={() => setAskClear(false)}>{t(lang, "取消", "Cancel")}</Button>
          <Button variant="danger" onClick={() => { setAskClear(false); act("clearQueuedPrompts"); }}>{t(lang, "全部清除", "Clear all")}</Button>
        </>}>
        <p className="tr-dialog-text">{t(lang, "这些消息会从队列中移除，不会发送。", "These messages will be removed from the queue and won't be sent.")}</p>
      </Dialog>
    </div>
  );
}
