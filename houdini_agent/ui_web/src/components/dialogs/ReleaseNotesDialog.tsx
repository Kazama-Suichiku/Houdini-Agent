// 帮助 › 更新日志：「新功能」对话框（对齐 Claude 桌面版）。每个版本一节：日期 + 版本号徽标，
// 下面按 新增 / 已改进 / 已修复 分组。数据来自 docs/release_notes.json（后端 releaseNotes），官网 /help/release-notes/ 同源。
import { useEffect, useState } from "react";
import { t, useLang } from "../../hooks";
import { Modal } from "./kit";
import { rpc } from "./rpc";

interface Release { version: string; date: string; added: string[]; improved: string[]; fixed: string[] }

function fmtDate(d: string, lang: "zh" | "en") {
  const [y, m, day] = d.split("-").map(Number);
  if (!y || !m || !day) return d;
  if (lang === "zh") return `${y}年${m}月${day}日`;
  return new Date(y, m - 1, day).toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" });
}

export function ReleaseNotesDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const lang = useLang();
  const [rels, setRels] = useState<Release[] | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    if (!open) return;
    rpc<string>("releaseNotes").then((s) => {
      const d = JSON.parse(s || "{}");
      setRels(d.releases || []);
      setErr(d.error || "");
    }).catch((e) => { setRels([]); setErr(String(e)); });
  }, [open, lang]);

  if (!open) return null;
  const kinds: [keyof Release, string][] = [
    ["added", t(lang, "新增", "New")],
    ["improved", t(lang, "已改进", "Improved")],
    ["fixed", t(lang, "已修复", "Fixed")],
  ];
  return (
    <Modal open onClose={onClose} width={640} className="rn-dialog" title={t(lang, "新功能", "What's new")}>
      <div className="rn-body">
        {rels === null ? <div className="kit-muted">{t(lang, "正在载入…", "Loading…")}</div>
          : !rels.length ? <div className="kit-note">{t(lang, "读取更新日志失败：", "Couldn't load release notes: ")}{err || "—"}</div>
          : rels.map((r) => (
            <section key={r.version} className="rn-ver">
              <div className="rn-head">
                <h3>{fmtDate(r.date, lang)}</h3>
                <span className="rn-badge">{r.version}</span>
              </div>
              {kinds.map(([k, label]) => (r[k] as string[]).length > 0 && (
                <div key={k}>
                  <div className="rn-kind">{label}</div>
                  <ul>{(r[k] as string[]).map((line, i) => <li key={i}>{line}</li>)}</ul>
                </div>
              ))}
            </section>
          ))}
      </div>
    </Modal>
  );
}
