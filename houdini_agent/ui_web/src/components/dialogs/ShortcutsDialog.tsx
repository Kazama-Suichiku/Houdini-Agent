// 键盘快捷键一览（帮助 → 键盘快捷键，Ctrl+/）。只列真正生效的快捷键；改了快捷键要同步这里。
import { t, useLang } from "../../hooks";
import { Button } from "../ui";
import { Modal } from "./kit";

type Row = [string, string, string];   // 键, 中文说明, 英文说明

const GROUPS: [string, string, Row[]][] = [
  ["全局", "General", [
    ["Ctrl+K", "命令面板", "Command palette"],
    ["Ctrl+N / Ctrl+Shift+O", "新对话", "New chat"],
    ["Ctrl+B", "收起 / 展开侧栏", "Toggle sidebar"],
    ["Ctrl+Shift+P", "场景面板", "Scene panels"],
    ["Ctrl+F", "在当前对话里查找", "Find in chat"],
    ["Ctrl+,", "设置", "Settings"],
    ["Ctrl+Shift+Space", "快速提问窗口（系统全局）", "Quick prompt window (system-wide)"],
    ["F1", "使用说明", "Help"],
    ["Ctrl+/", "键盘快捷键", "Keyboard shortcuts"],
    ["F12", "开发者工具（网页）", "Developer tools (web page)"],
  ]],
  ["输入框", "Composer", [
    ["Enter", "发送", "Send"],
    ["Shift+Enter", "换行", "New line"],
    ["Ctrl+Enter", "回复进行中：排到这一轮之后", "While replying: queue after this turn"],
    ["Esc", "停止当前回复", "Stop the current reply"],
    ["Tab", "采用灰色的预测下一句", "Accept the suggested prompt"],
    ["@", "引用场景节点路径", "Reference a scene node path"],
    ["/", "斜杠命令（/help 列出全部）", "Slash commands (/help lists them)"],
    ["Ctrl+V", "粘贴剪贴板图片", "Paste image from clipboard"],
    ["↑ ↓ · Enter / Tab", "在补全列表里选择", "Pick from the completion list"],
  ]],
];

export function ShortcutsDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const lang = useLang();
  if (!open) return null;
  return (
    <Modal open onClose={onClose} width={520} title={t(lang, "键盘快捷键", "Keyboard shortcuts")}
      footer={<Button variant="primary" onClick={onClose}>{t(lang, "完成", "Done")}</Button>}>
      <div className="dlg-keys">
        {GROUPS.map(([zh, en, rows]) => (
          <section key={en}>
            <h4>{t(lang, zh, en)}</h4>
            {rows.map(([k, rz, re]) => (
              <div key={k} className="dlg-keys-row">
                <span>{t(lang, rz, re)}</span>
                <span className="dlg-keys-k">{k.split(" / ").map((x) => <kbd key={x} className="ui-kbd">{x}</kbd>)}</span>
              </div>
            ))}
          </section>
        ))}
      </div>
    </Modal>
  );
}
