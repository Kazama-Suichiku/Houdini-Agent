// 所有弹窗的挂载点：监听 Controller 信号（openSettingsDialog …）与本地事件 ui:open-dialog {name, ...}。
// 对应 Main.qml 末尾的 Connections 块。
import { useEffect, useState } from "react";
import { onEvent } from "../../bridge";
import { useSignal } from "../../hooks";
import { SettingsDialog, normalizePage, type SettingsPage } from "../settings/SettingsDialog";
import {
  ApiKeyDialog, ConfirmDialog, CustomProviderDialog, FontDialog, HoudiniPickerDialog, InfoDialog, TokenDialog,
  type ConfirmReq, type CustomReq,
} from "./SimpleDialogs";
import { SubscriptionDialog } from "./SubscriptionDialog";
import { TemplatesDialog } from "./TemplatesDialog";
import { ProjectDialog } from "./ProjectDialog";
import { rpc } from "./rpc";
import "./dialogs.css";

type Simple = "subscription" | "token" | "font" | "templates" | "project" | "houdini-picker";

export function DialogsHost() {
  const [settings, setSettings] = useState<{ open: boolean; page: SettingsPage }>({ open: false, page: "general" });
  const [simple, setSimple] = useState<Record<Simple, boolean>>({
    subscription: false, token: false, font: false, templates: false, project: false, "houdini-picker": false,
  });
  const [confirms, setConfirms] = useState<ConfirmReq[]>([]);
  const [info, setInfo] = useState<{ title: string; body: string } | null>(null);
  const [update, setUpdate] = useState<{ title: string; body: string } | null>(null);
  const [apiKey, setApiKey] = useState<string | null>(null);
  const [custom, setCustom] = useState<CustomReq | null>(null);

  const show = (k: Simple) => setSimple((s) => ({ ...s, [k]: true }));
  const hide = (k: Simple) => setSimple((s) => ({ ...s, [k]: false }));
  const openSettings = (page?: string) => setSettings({ open: true, page: normalizePage(page) });

  /* ---- Controller 信号 ---- */
  useSignal("openSettingsDialog", () => openSettings("general"));
  useSignal("openRulesDialog", () => openSettings("rules"));
  useSignal("openPluginsDialog", () => openSettings("plugins"));
  useSignal("openMemoryDialog", () => openSettings("memory"));
  useSignal("openSubscriptionDialog", () => show("subscription"));
  useSignal("openTokenDialog", () => show("token"));
  useSignal("openFontDialog", () => show("font"));
  useSignal("openTemplates", () => show("templates"));
  useSignal("openApiKeyDialog", (provider: string) => setApiKey(String(provider || "")));
  useSignal("openInfoDialog", (title: string, body: string) => setInfo({ title: String(title || ""), body: String(body || "") }));
  useSignal("openUpdateDialog", (title: string, body: string) => setUpdate({ title: String(title || ""), body: String(body || "") }));
  useSignal("openConfirmDialog", (title: string, body: string, token: string) =>
    setConfirms((q) => [...q, { title: String(title || ""), body: String(body || ""), token: String(token || "") }]));
  useSignal("openCustomProviderDialog", (url: string, key: string, model: string, anthropic: boolean, ctx: string | number, vision: boolean) =>
    setCustom({ url: url || "", key: key || "", model: model || "", anthropic: !!anthropic, context: String(ctx || "128000"), vision: !!vision }));

  /* ---- 本地事件（其他区域打开弹窗） ---- */
  useEffect(() => onEvent((ev) => {
    if (ev.kind !== "ui:open-dialog") return;
    const d = (ev.data || {}) as Record<string, any>;
    switch (String(d.name || "")) {
      case "settings": openSettings(d.page); break;
      case "providers": case "models": openSettings("models"); break;
      case "appearance": openSettings("appearance"); break;
      case "memory": openSettings("memory"); break;
      case "rules": openSettings("rules"); break;
      case "plugins": case "tools": case "skills": openSettings("plugins"); break;
      case "about": openSettings("about"); break;
      case "update": case "updates":
        if (d.title || d.body) setUpdate({ title: String(d.title || ""), body: String(d.body || "") });
        else openSettings("updates");
        break;
      case "subscription":
        if (d.provider) rpc("openProviderApiKey", d.provider).catch(() => show("subscription"));
        else show("subscription");
        break;
      case "api-key": case "apikey": setApiKey(String(d.provider || "")); break;
      case "meshy-key": setApiKey("meshy"); break;
      case "custom-provider":
        if (d.url !== undefined) setCustom({ url: d.url || "", key: d.key || "", model: d.model || "", anthropic: !!d.anthropic, context: String(d.context || "128000"), vision: !!d.vision });
        else openSettings("models");
        break;
      case "token": case "tokens": case "context": show("token"); break;
      case "font": show("font"); break;
      case "templates": show("templates"); break;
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
      <TemplatesDialog open={simple.templates} onClose={() => hide("templates")} />
      <ProjectDialog open={simple.project} onClose={() => hide("project")} />
      <TokenDialog open={simple.token} onClose={() => hide("token")} />
      <FontDialog open={simple.font} onClose={() => hide("font")} />
      <HoudiniPickerDialog open={simple["houdini-picker"]} onClose={() => hide("houdini-picker")} />
      <SubscriptionDialog open={simple.subscription} onClose={() => hide("subscription")} />
      <ApiKeyDialog provider={apiKey} onClose={() => setApiKey(null)} />
      <CustomProviderDialog req={custom} onClose={() => setCustom(null)} />
      <InfoDialog req={update} update onClose={() => setUpdate(null)} />
      <InfoDialog req={info} onClose={() => setInfo(null)} />
      <ConfirmDialog req={confirms[0] || null} onDone={() => setConfirms((q) => q.slice(1))} />
    </>
  );
}
