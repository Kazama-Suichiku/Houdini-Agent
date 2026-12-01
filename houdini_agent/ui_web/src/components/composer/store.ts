// 输入框的前端状态：模式（Agent / Ask / Plan，后端没有对应属性，只有 setMode Slot）与草稿。
// 放在模块级 store 里，首页 ↔ 对话页切换（组件重挂载）时不丢。
import { create } from "zustand";

export type Mode = "Agent" | "Ask" | "Plan";

export const useComposer = create<{
  mode: Mode;
  draft: string;
  setMode: (m: Mode) => void;
  setDraft: (s: string) => void;
}>((set) => ({
  mode: "Agent",
  draft: "",
  setMode: (mode) => set({ mode }),
  setDraft: (draft) => set({ draft }),
}));
