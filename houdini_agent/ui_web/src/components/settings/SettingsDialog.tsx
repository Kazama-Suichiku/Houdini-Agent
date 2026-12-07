// 设置窗口：左侧分类导航 + 右侧内容。对应 QML SettingsWindow + ManagementPanel（Skills/记忆内嵌）。
import { useEffect, useState, type ReactNode } from "react";
import {
  Blocks, Brain, CreditCard, Cpu, Image, Info, MessagesSquare, Palette, Puzzle, RefreshCw, Settings, Users, X,
} from "lucide-react";
import { IconButton, cx } from "../ui";
import { t, useLang } from "../../hooks";
import { Modal } from "../dialogs/kit";
import { AboutPage, AppearancePage, GeneralPage, SessionsPage, UpdatesPage } from "./PagesBasic";
import { ImagesPage, ModelsPage, SubscriptionPage } from "./PagesModels";
import { AppsPage, MemoryPage, SkillsPage } from "./PagesManage";
import { CommunityPage } from "../community/CommunityPage";
import "./settings.css";

export type SettingsPage =
  | "general" | "appearance" | "models" | "subscription" | "images" | "memory" | "skills" | "apps"
  | "sessions" | "community" | "updates" | "about";

/** 外部可能传入的别名（QML 旧分区名 / 其他工程师的叫法） */
export function normalizePage(p?: string): SettingsPage {
  const m: Record<string, SettingsPage> = {
    model: "models", providers: "models", provider: "models", appearance: "appearance", theme: "appearance",
    font: "appearance", sub: "subscription", subscriptions: "subscription", image: "images", memory_mgr: "memory",
    update: "updates", version: "about", session: "sessions", plugin: "apps", plugins: "apps", app: "apps", account: "community",
  };
  const k = String(p || "general");
  return (m[k] || k) as SettingsPage;
}

export function SettingsDialog({ open, page, onClose }: { open: boolean; page: SettingsPage; onClose: () => void }) {
  const lang = useLang();
  const [sec, setSec] = useState<SettingsPage>(page);
  useEffect(() => {
    if (open) setSec(page);
  }, [open, page]);
  if (!open) return null;

  const nav: ({ grp: string } | { id: SettingsPage; name: string; icon: ReactNode })[] = [
    { id: "general", name: t(lang, "常规", "General"), icon: <Settings /> },
    { id: "appearance", name: t(lang, "外观", "Appearance"), icon: <Palette /> },
    { id: "models", name: t(lang, "模型与供应商", "Models & providers"), icon: <Cpu /> },
    { id: "subscription", name: t(lang, "订阅", "Subscriptions"), icon: <CreditCard /> },
    { id: "images", name: t(lang, "图片生成", "Image generation"), icon: <Image /> },
    { id: "sessions", name: t(lang, "会话", "Sessions"), icon: <MessagesSquare /> },
    { id: "community", name: t(lang, "社区账号", "Community"), icon: <Users /> },
    { grp: t(lang, "扩展", "Extensions") },
    { id: "memory", name: t(lang, "记忆", "Memory"), icon: <Brain /> },
    { id: "skills", name: "Skills", icon: <Puzzle /> },
    { id: "apps", name: t(lang, "软件", "Apps"), icon: <Blocks /> },
    { grp: t(lang, "应用", "App") },
    { id: "updates", name: t(lang, "更新", "Updates"), icon: <RefreshCw /> },
    { id: "about", name: t(lang, "关于", "About"), icon: <Info /> },
  ];
  const title = (nav.find((n) => "id" in n && n.id === sec) as { name: string } | undefined)?.name || "";
  const wide = sec === "skills" || sec === "memory" || sec === "models" || sec === "apps";

  return (
    <Modal open onClose={onClose} width={960} className="st-dialog">
      <div className="st">
        <nav className="st-nav">
          <div className="st-nav-title">{t(lang, "设置", "Settings")}</div>
          {nav.map((n, i) => "grp" in n ? <div key={i} className="st-nav-grp">{n.grp}</div> : (
            <button key={n.id} className={cx("st-nav-item", sec === n.id && "is-on")} onClick={() => setSec(n.id)}>
              {n.icon}
              <span>{n.name}</span>
            </button>
          ))}
        </nav>
        <div className="st-body">
          <div className="st-top">
            <h2 className="st-title">{title}</h2>
            <IconButton icon={<X />} label={t(lang, "关闭", "Close")} shortcut="Esc" onClick={onClose} />
          </div>
          <div className={cx("st-content", wide && "is-wide")} key={sec}>
            {sec === "general" && <GeneralPage />}
            {sec === "appearance" && <AppearancePage />}
            {sec === "models" && <ModelsPage />}
            {sec === "subscription" && <SubscriptionPage />}
            {sec === "images" && <ImagesPage />}
            {sec === "sessions" && <SessionsPage />}
            {sec === "community" && <CommunityPage />}
            {sec === "memory" && <MemoryPage />}
            {sec === "skills" && <SkillsPage />}
            {sec === "apps" && <AppsPage />}
            {sec === "updates" && <UpdatesPage />}
            {sec === "about" && <AboutPage />}
          </div>
        </div>
      </div>
    </Modal>
  );
}
