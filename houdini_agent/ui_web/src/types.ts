// 与 Python 侧 WebBridge 的数据契约（见 ../PROTOCOL.md）。
// Block 的字段来自 Controller 生成的 dict；未列出的字段原样透传，用索引签名兜底。

export type Json = any;

export interface Block {
  kind: string; // thinking | thinking_group | exec | prose | code | codepreview | todo | nodeop | nodeop_group
  //               | image | concept | meshy | confirm | askq | compaction | queued | ...
  [k: string]: Json;
}

export interface Row {
  index: number;
  type: "user" | "ai" | "plan" | string;
  payload: Record<string, Json>;
  blocks: Block[];
}

export interface Snapshot {
  controller: Record<string, Json>;
  window: Record<string, Json> | null;
  methods: Record<string, string[]>;
  rows: Row[];
}

export type BridgeEvent =
  | { kind: "state"; data: { target: "controller" | "window"; values: Record<string, Json> } }
  | { kind: "signal"; data: { target: "controller" | "window"; name: string; args: Json[] } }
  | { kind: "rows"; data: Row[] }
  | { kind: "row"; data: { row: Row; count: number } }
  | { kind: string; data: Json };
