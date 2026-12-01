// 项目工作区（绑定 .hip 目录 + 专属说明）与配置包导出/导入。对应 QML ProjectDialog。
// QML 用系统文件对话框选路径；网页里没有原生保存对话框，改为填写本机路径。
import { useEffect, useState } from "react";
import { Download, FolderKanban, Pencil, Trash2, Upload } from "lucide-react";
import { Button, IconButton, cx } from "../ui";
import { useSignal } from "../../hooks";
import { t, useLang } from "../../hooks";
import { Badge, Empty, Field, Modal, Segmented, TextArea, TextInput } from "./kit";
import { rpc, rpcSafe } from "./rpc";

interface Project { id: string; name: string; root_dir: string; instructions: string; active: boolean }

export function ProjectDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const lang = useLang();
  const [items, setItems] = useState<Project[]>([]);
  const [edit, setEdit] = useState({ id: "", name: "", dir: "", ins: "" });
  const [tab, setTab] = useState<"projects" | "bundle">("projects");
  const [bundlePath, setBundlePath] = useState("");
  const load = () => rpcSafe<Project[]>([], "projectItems").then(setItems);
  useEffect(() => {
    if (!open) return;
    setTab("projects");
    setEdit({ id: "", name: "", dir: "", ins: "" });
    load();
  }, [open]);
  useSignal("projectsChanged", () => open && load());
  if (!open) return null;

  const save = () => {
    if (!edit.name.trim()) return;
    rpc("saveProject", edit.id, edit.name.trim(), edit.dir.trim(), edit.ins.trim()).then(load).catch(() => {});
    setEdit({ id: "", name: "", dir: "", ins: "" });
  };
  const fileUrl = (p: string) => (p.startsWith("file:") ? p : "file:///" + p.replace(/\\/g, "/").replace(/^\/+/, ""));

  return (
    <Modal open onClose={onClose} width={620} title={t(lang, "项目工作区", "Project workspaces")}
      subtitle={t(lang, "为 .hip 工程绑定专属说明，切换到对应工程时自动注入提示词。", "Bind instructions to a .hip project; they are injected automatically when that scene is active.")}>
      <div className="prj">
        <Segmented value={tab} onChange={setTab} options={[
          { key: "projects", label: t(lang, "项目", "Projects") },
          { key: "bundle", label: t(lang, "配置包", "Config bundle") },
        ]} />
        {tab === "projects" ? (
          <>
            <div className="prj-form">
              <div className="dlg-form-2">
                <Field label={t(lang, "项目名", "Name")}>
                  <TextInput value={edit.name} placeholder={t(lang, "如：Forest Shot010", "e.g. Forest Shot010")}
                    onChange={(e) => setEdit({ ...edit, name: e.target.value })} />
                </Field>
                <Field label={t(lang, ".hip 工程目录（可选）", ".hip folder (optional)")}>
                  <div className="prj-path">
                    <TextInput mono value={edit.dir} placeholder="D:/projects/forest"
                      onChange={(e) => setEdit({ ...edit, dir: e.target.value })} />
                    <Button size="sm" variant="secondary" onClick={async () => {
                      const p = await rpc<string>("pickFolder", t(lang, "选择 .hip 工程目录", "Choose the .hip folder"));
                      if (p) setEdit({ ...edit, dir: p });
                    }}>{t(lang, "浏览…", "Browse…")}</Button>
                  </div>
                </Field>
              </div>
              <Field label={t(lang, "项目专属规范", "Project instructions")}>
                <TextArea rows={3} value={edit.ins}
                  placeholder={t(lang, "自动注入提示词，如：渲染器 Karma XPU、米制单位、命名规范…", "Injected into the prompt, e.g. Karma XPU, metric units, naming rules…")}
                  onChange={(e) => setEdit({ ...edit, ins: e.target.value })} />
              </Field>
              <div className="prj-form-actions">
                {edit.id && <Button variant="ghost" onClick={() => setEdit({ id: "", name: "", dir: "", ins: "" })}>{t(lang, "取消编辑", "Cancel edit")}</Button>}
                <Button variant="primary" disabled={!edit.name.trim()} onClick={save}>
                  {edit.id ? t(lang, "更新项目", "Update project") : t(lang, "保存项目", "Save project")}
                </Button>
              </div>
            </div>
            {items.length === 0 ? (
              <Empty icon={<FolderKanban />} title={t(lang, "暂无绑定项目", "No projects yet")}
                desc={t(lang, "添加后切换到对应 .hip 会自动生效。", "Once added, it activates when you open the matching .hip.")} />
            ) : (
              <div className="kit-list">
                {items.map((p) => (
                  <div key={p.id} className={cx("kit-item", edit.id === p.id && "is-editing")}>
                    <div className="kit-item-main">
                      <div className="kit-item-title">
                        <span>{p.name}</span>
                        {p.active && <Badge tone="ok">{t(lang, "已激活", "Active")}</Badge>}
                      </div>
                      <div className="kit-item-meta">{p.root_dir || t(lang, "手动切换", "Manual")}</div>
                      {p.instructions && <div className="kit-item-desc">{p.instructions}</div>}
                    </div>
                    <div className="kit-item-actions">
                      <Button size="sm" variant={p.active ? "ghost" : "secondary"} onClick={() => rpc("selectProject", p.active ? "" : p.id)}>
                        {p.active ? t(lang, "取消激活", "Deactivate") : t(lang, "启用", "Activate")}
                      </Button>
                      <IconButton size="sm" icon={<Pencil />} label={t(lang, "编辑", "Edit")}
                        onClick={() => setEdit({ id: p.id, name: p.name, dir: p.root_dir, ins: p.instructions })} />
                      <IconButton size="sm" icon={<Trash2 />} label={t(lang, "删除", "Delete")}
                        onClick={() => rpc("deleteProject", p.id).then(load)} />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </>
        ) : (
          <div className="prj-bundle">
            <div className="kit-note">
              {t(lang, "配置包包含外观、我的模板、项目、值班任务和规则，不含任何 API Key，可安全分享给团队。", "A bundle carries appearance, templates, projects, watch tasks and rules — never API keys — so it is safe to share.")}
            </div>
            <Field label={t(lang, "文件路径（.json）", "File path (.json)")}>
              <div className="prj-path">
                <TextInput mono value={bundlePath} placeholder={t(lang, "留空则导入/导出时弹出选择框", "Leave empty to choose when importing/exporting")}
                  onChange={(e) => setBundlePath(e.target.value)} />
                <Button size="sm" variant="secondary" onClick={async () => {
                  const p = await rpc<string>("pickFile", t(lang, "选择配置包", "Choose a bundle"), "JSON (*.json)", false);
                  if (p) setBundlePath(p);
                }}>{t(lang, "浏览…", "Browse…")}</Button>
              </div>
            </Field>
            <div className="prj-form-actions">
              <Button variant="secondary" onClick={async () => {
                const p = bundlePath.trim() || await rpc<string>("pickFile", t(lang, "选择配置包", "Choose a bundle"), "JSON (*.json)", false);
                if (!p) return;
                setBundlePath(p);
                rpc("importConfigBundle", fileUrl(p));
              }}>
                <Upload size={14} />{t(lang, "导入", "Import")}
              </Button>
              <Button variant="primary" onClick={async () => {
                const p = bundlePath.trim() || await rpc<string>("pickFile", t(lang, "导出配置包", "Export bundle"), "JSON (*.json)", true);
                if (!p) return;
                setBundlePath(p);
                rpc("exportConfigBundle", fileUrl(p));
              }}>
                <Download size={14} />{t(lang, "导出", "Export")}
              </Button>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}
