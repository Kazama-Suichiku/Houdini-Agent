// 主区视图：对话 / 插件目录 / 社区。插件页内部的位置（首页、某分区全部、详情）也放这里，
// 这样从侧栏 / 命令面板 / 设置别名跳进来时能直接定位。
import { create } from "zustand";

export type MainView = "chat" | "plugins" | "community";
export type PluginSection = "installed" | "official" | "featured" | "mcp" | "mcp_login" | "mcp_key" | "approval" | "skills" | "latest" | "unverified";

interface ViewState {
  view: MainView;
  detailId: string | null;
  section: PluginSection | null;
  query: string;                      // 进分区时带过去的搜索词（未验证分区用）
  openPlugins: (detailId?: string | null) => void;
  openCommunity: () => void;
  openSection: (s: PluginSection | null, query?: string) => void;
  openDetail: (id: string | null) => void;
  backToChat: () => void;
}

export const useMainView = create<ViewState>((set) => ({
  view: "chat",
  detailId: null,
  section: null,
  query: "",
  openPlugins: (detailId = null) => set({ view: "plugins", detailId, section: null }),
  openCommunity: () => set({ view: "community", detailId: null, section: null }),
  openSection: (section, query = "") => set({ section, query, detailId: null }),
  openDetail: (detailId) => set({ detailId }),
  backToChat: () => set({ view: "chat", detailId: null, section: null }),
}));

export const openPluginsPage = (detailId?: string | null) => useMainView.getState().openPlugins(detailId);
