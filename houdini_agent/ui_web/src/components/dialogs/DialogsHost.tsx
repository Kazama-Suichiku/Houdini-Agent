// 所有弹窗的挂载点：监听 Controller 信号（openSettingsDialog …）与本地事件 ui:open-dialog {name, ...}。
// 对应 Main.qml 末尾的 Connections 块。
import { useEffect, useState } from "react";
import { onEvent } from "../../bridge";
import { useSignal } from "../../hooks";
import { SettingsDialog, isPluginsAlias, normalizePage, type SettingsPage } from "../settings/SettingsDialog";
import { openPluginsPage } from "../plugins/view";
import {
  ApiKeyDialog, ConfirmDialog, FontDialog, HoudiniPickerDialog, InfoDialog, TokenDialog,
  type ConfirmReq,
} from "./SimpleDialogs";
import { SubscriptionDialog } from "./SubscriptionDialog";
import { ProjectDialog } from "./ProjectDialog";
import { ShortcutsDialog } from "./ShortcutsDialog";
import { FeedbackDialog } from "./FeedbackDialog";
import { ReleaseNotesDialog } from "./ReleaseNotesDialog";
import { rpc } from "./rpc";
import "./dialogs.css";

type Simple = "subscription" | "token" | "font" | "project" | "houdini-picker" | "shortcuts" | "feedback" | "release-notes";

export function DialogsHost() {
  const [settings, setSettings] = useState<{ open: boolean; page: SettingsPage }>({ open: false, page: "general" });
  const [simple, setSimple] = useState<Record<Simple, boolean>>({
    subscription: false, token: false, font: false, project: false, "houdini-picker": false, shortcuts: false, feedback: false, "release-notes": false,
  });
  const [confirms, setConfirms] = useState<ConfirmReq[]>([]);
  const [info, setInfo] = useState<{ title: string; body: string } | null>(null);
  const [apiKey, setApiKey] = useState<string | null>(null);

  const show = (k: Simple) => setSimple((s) => ({ ...s, [k]: true }));
  const hide = (k: Simple) => setSimple((s) => ({ ...s, [k]: false }));
  const openSettings = (page?: string) => {
    if (isPluginsAlias(page)) openPluginsPage();
    else setSettings({ open: true, page: normalizePage(page) });
  };

  /* ---- Controller 信号 ---- */
  useSignal("openSettingsDialog", () => openSettings("general"));
  useSignal("openModelsSettings", () => openSettings("models"));
  useSignal("openSkillsDialog", () => openSettings("skills"));
  useSignal("openMemoryDialog", () => openSettings("memory"));
  useSignal("openSubscriptionDialog", () => show("subscription"));
  useSignal("openTokenDialog", () => show("token"));
  useSignal("openFontDialog", () => show("font"));
  useSignal("openApiKeyDialog", (provider: string) => setApiKey(String(provider || "")));
  useSignal("openInfoDialog", (title: string, body: string) => setInfo({ title: String(title || ""), body: String(body || "") }));
  useSignal("openConfirmDialog", (title: string, body: string, token: string) =>
    setConfirms((q) => [...q, { title: String(title || ""), body: String(body || ""), token: String(token || "") }]));

  /* ---- 本地事件（其他区域打开弹窗） ---- */
  useEffect(() => onEvent((ev) => {
    if (ev.kind !== "ui:open-dialog") return;
    const d = (ev.data || {}) as Record<string, any>;
    switch (String(d.name || "")) {
      case "settings": openSettings(d.page); break;
      case "providers": case "models": openSettings("models"); break;
      case "appearance": openSettings("appearance"); break;
      case "memory": openSettings("memory"); break;
      case "skills": openSettings("skills"); break;
      case "plugins": case "plugin": case "apps": openPluginsPage(d.id ? String(d.id) : null); break;
      case "about": openSettings("about"); break;
      case "update": case "updates": openSettings("updates"); break;
      case "subscription":
        if (d.provider) rpc("openProviderApiKey", d.provider).catch(() => show("subscription"));
        else show("subscription");
        break;
      case "api-key": case "apikey": setApiKey(String(d.provider || "")); break;
      case "meshy-key": setApiKey("meshy"); break;
      case "custom-provider": openSettings("models"); break;
      case "token": case "tokens": case "context": show("token"); break;
      case "font": show("font"); break;
      case "shortcuts": show("shortcuts"); break;
      case "feedback": show("feedback"); break;
      case "release-notes": show("release-notes"); break;
      case "project": case "projects": show("project"); break;
      case "houdini-picker": case "houdini": show("houdini-picker"); break;
      case "library": rpc("setLibraryOpen", true).catch(() => {}); break;
      case "info": setInfo({ title: String(d.title || ""), body: String(d.body || "") }); break;
      default: break;
    }
  }), []);

  return (
    <>
      <SettingsDialog open={settings.open} page={settings.page} onClose={() => setSettings((s) => ({ ...s, open: false }))} />
      <ProjectDialog open={simple.project} onClose={() => hide("project")} />
      <TokenDialog open={simple.token} onClose={() => hide("token")} />
      <FontDialog open={simple.font} onClose={() => hide("font")} />
      <ShortcutsDialog open={simple.shortcuts} onClose={() => hide("shortcuts")} />
      <FeedbackDialog open={simple.feedback} onClose={() => hide("feedback")} />
      <ReleaseNotesDialog open={simple["release-notes"]} onClose={() => hide("release-notes")} />
      <HoudiniPickerDialog open={simple["houdini-picker"]} onClose={() => hide("houdini-picker")} />
      <SubscriptionDialog open={simple.subscription} onClose={() => hide("subscription")} />
      <ApiKeyDialog provider={apiKey} onClose={() => setApiKey(null)} />
      <InfoDialog req={info} onClose={() => setInfo(null)} />
      <ConfirmDialog req={confirms[0] || null} onDone={() => setConfirms((q) => q.slice(1))} />
    </>
  );
}
