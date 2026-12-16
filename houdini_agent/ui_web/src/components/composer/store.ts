// 输入框的前端状态：草稿。模式（Agent / Ask / Plan）是后端的 mode 属性，每个会话各自的。
// 放在模块级 store 里，首页 ↔ 对话页切换（组件重挂载）时不丢。
import { create } from "zustand";

export type Mode = "Agent" | "Ask" | "Plan";

export const useComposer = create<{
  draft: string;
  setDraft: (s: string) => void;
}>((set) => ({
  draft: "",
  setDraft: (draft) => set({ draft }),
}));
