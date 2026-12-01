// 模板库：左侧分类（Meshy / Houdini 各类 / 我的模板）+ 右侧列表 + 新建/编辑我的模板。
// 插入即填进输入框（insertTemplate → prefillComposer）并关闭。对应 QML TemplateLibrary。
import { Fragment, useEffect, useMemo, useState } from "react";
import { AlertTriangle, Bookmark, Box, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { Button, IconButton, cx } from "../ui";
import { useSignal } from "../../hooks";
import { t, useLang } from "../../hooks";
import { Badge, Empty, Field, Modal, TextArea, TextInput } from "./kit";
import { parseJson, rpc, rpcSafe } from "./rpc";

interface Tpl { id?: string; ty?: string; cat?: string; t?: string; body?: string; note?: string; scratch?: boolean }
interface Lib { meshy: Tpl[]; hou: Tpl[]; mine: Tpl[] }

const EMPTY: Lib = { meshy: [], hou: [], mine: [] };
const PH = /\{\{([^:}]+):?([^}]*)\}\}/g;

/** 把 {{名称:默认值}} 渲染成高亮的占位片段 */
function Body({ text }: { text: string }) {
  const parts: (string | { n: string; d: string })[] = [];
  let last = 0;
  for (const m of text.matchAll(PH)) {
    if (m.index! > last) parts.push(text.slice(last, m.index));
    parts.push({ n: m[1], d: m[2] });
    last = m.index! + m[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return (
    <>
      {parts.map((p, i) => typeof p === "string" ? <Fragment key={i}>{p}</Fragment> : (
        <span key={i} className="tpl-ph" title={p.n}>{p.d || p.n}</span>
      ))}
    </>
  );
}

export function TemplatesDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const lang = useLang();
  const [lib, setLib] = useState<Lib>(EMPTY);
  const [cat, setCat] = useState("meshy");
  const [q, setQ] = useState("");
  const [form, setForm] = useState<{ id: string; name: string; body: string } | null>(null);
  const [err, setErr] = useState("");
  const load = () => rpcSafe<string>("", "templateLibrary").then((s) => setLib({ ...EMPTY, ...parseJson<Lib>(s, EMPTY) }));
  useEffect(() => {
    if (!open) return;
    setCat("meshy");
    setQ("");
    setForm(null);
    load();
  }, [open]);
  useSignal("templatesChanged", () => open && load());
  useEffect(() => {
    if (open) load();
  }, [lang]);

  const houCats = useMemo(() => {
    const out: string[] = [];
    lib.hou.forEach((x) => x.cat && !out.includes(x.cat) && out.push(x.cat));
    return out;
  }, [lib]);
  const rowsFor = (k: string) => (k === "meshy" ? lib.meshy : k === "mine" ? lib.mine : lib.hou.filter((x) => x.cat === k));
  const rows = useMemo(() => {
    const ql = q.trim().toLowerCase();
    if (!ql) return rowsFor(cat);
    return [...lib.meshy, ...lib.hou, ...lib.mine].filter((x) =>
      `${x.t || ""} ${x.body || ""} ${x.ty || ""}`.toLowerCase().includes(ql));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lib, cat, q]);
  if (!open) return null;

  const catLabel = (k: string) => (k === "meshy" ? "Meshy" : k === "mine" ? t(lang, "我的模板", "My templates") : k);
  const save = async () => {
    if (!form) return;
    const r = parseJson<{ ok?: boolean; error?: string }>(
      await rpcSafe<string>("", "saveTemplate", JSON.stringify({ id: form.id || undefined, name: form.name, body: form.body })), {});
    if (r.ok === false) {
      setErr(r.error || t(lang, "保存失败", "Save failed"));
      return;
    }
    setForm(null);
    setErr("");
    setCat("mine");
    load();
  };
  const insert = (body: string) => {
    rpc("insertTemplate", body).catch(() => {});
    onClose();
  };

  return (
    <Modal open onClose={onClose} width={860} className="tpl-dialog">
      <div className="tpl">
        <nav className="tpl-nav">
          <div className="tpl-nav-title">{t(lang, "模板库", "Templates")}</div>
          {["meshy", ...houCats, "mine"].map((k) => (
            <Fragment key={k}>
              {k === "mine" && <div className="tpl-nav-sep" />}
              {k === houCats[0] && <div className="tpl-nav-group">Houdini</div>}
              <button className={cx("tpl-nav-item", cat === k && !q && "is-on")} onClick={() => {
                setCat(k);
                setQ("");
                setForm(null);
              }}>
                {k === "meshy" ? <Box size={14} /> : k === "mine" ? <Bookmark size={14} /> : <span className="tpl-nav-dot" />}
                <span className="tpl-nav-label">{catLabel(k)}</span>
                <span className="tpl-nav-count">{rowsFor(k).length}</span>
              </button>
            </Fragment>
          ))}
        </nav>
        <div className="tpl-main">
          <div className="tpl-head">
            <div className="tpl-search">
              <Search size={14} />
              <input value={q} placeholder={t(lang, "搜索模板", "Search templates")} onChange={(e) => setQ(e.target.value)} />
            </div>
            <Button variant="secondary" size="sm" onClick={() => {
              setForm({ id: "", name: "", body: "" });
              setErr("");
            }}><Plus size={13} />{t(lang, "新建模板", "New template")}</Button>
            <IconButton icon={<span className="tpl-x">×</span>} label={t(lang, "返回对话", "Back to chat")} onClick={onClose} />
          </div>
          <div className="tpl-title">{q ? t(lang, "搜索结果", "Results") : catLabel(cat)}</div>
          <div className="tpl-list">
            {form && (
              <div className="tpl-form">
                <Field label={t(lang, "名称", "Name")}>
                  <TextInput autoFocus value={form.name} placeholder={t(lang, "例如：我的破碎参数", "e.g. My fracture setup")}
                    onChange={(e) => setForm({ ...form, name: e.target.value })} />
                </Field>
                <Field label={t(lang, "内容", "Prompt")}
                  hint={t(lang, "想留个能改的空，就写 {{名称:默认值}}，插入时点一下就能改。", "Leave an editable slot with {{name:default}}.")}>
                  <TextArea rows={5} value={form.body}
                    placeholder={t(lang, "比如：生成一个 {{物体:宝箱}}，{{风格:写实}}风格，导进场景。", "e.g. Generate a {{object:treasure chest}} in {{style:realistic}} style and import it.")}
                    onChange={(e) => setForm({ ...form, body: e.target.value })} />
                </Field>
                {err && <div className="dlg-err">{err}</div>}
                <div className="tpl-form-actions">
                  <Button variant="ghost" onClick={() => setForm(null)}>{t(lang, "取消", "Cancel")}</Button>
                  <Button variant="primary" disabled={!form.body.trim()} onClick={save}>{t(lang, "保存", "Save")}</Button>
                </div>
              </div>
            )}
            {rows.length === 0 && !form ? (
              <Empty icon={<Bookmark />} title={t(lang, "还没有模板", "No templates yet")}
                desc={t(lang, "点右上「新建模板」，把常用的提示词存起来。", "Use “New template” to save prompts you reuse.")} />
            ) : rows.map((r, i) => {
              const mine = !!r.id && lib.mine.includes(r);
              return (
                <div key={(r.id || "") + i} className={cx("tpl-row", cat === "meshy" && !q && "is-meshy")}>
                  <div className="tpl-row-main">
                    <div className="tpl-row-top">
                      <span className="tpl-row-name">{r.t || t(lang, "未命名模板", "Untitled")}</span>
                      {r.ty && <Badge tone={cat === "meshy" ? "ok" : "muted"}>{r.ty}</Badge>}
                      {r.scratch && <Badge tone="accent">{t(lang, "从零开始", "From scratch")}</Badge>}
                    </div>
                    <div className="tpl-row-body"><Body text={r.body || ""} /></div>
                    {r.note && <div className="tpl-row-note"><AlertTriangle size={12} />{r.note}</div>}
                  </div>
                  <div className="tpl-row-actions">
                    {mine && (
                      <>
                        <IconButton size="sm" icon={<Pencil />} label={t(lang, "编辑", "Edit")}
                          onClick={() => setForm({ id: r.id!, name: r.t || "", body: r.body || "" })} />
                        <IconButton size="sm" icon={<Trash2 />} label={t(lang, "删除", "Delete")}
                          onClick={() => rpc("deleteTemplate", r.id).then(load)} />
                      </>
                    )}
                    <Button size="sm" variant={cat === "meshy" && !q ? "primary" : "secondary"} onClick={() => insert(r.body || "")}>
                      {t(lang, "插入", "Insert")}
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </Modal>
  );
}
