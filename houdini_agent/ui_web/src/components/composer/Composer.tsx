// 输入框（Claude 式圆角卡片）：图片缩略图、自增高文本框、底栏 [+][模式][Think][权限] …… [麦克风][模型][上下文][发送/停止]。
// 运行中（对齐 Claude 桌面端）：Enter 发送，模型下一步读到；Ctrl+Enter 排到之后（输入框顶部的排队托盘）；Esc 停止。
// `/` 斜杠命令与 `@` 节点路径补全；prefillComposer 信号填充输入框。
import { Fragment, useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import {
  ArrowUp, ChevronDown, ClipboardPaste, Image as ImageIcon, Mic, Plus, ShieldCheck, ShieldOff,
  Slash, Square, AtSign, X, Trash2, Plug,
} from "lucide-react";
import { ConnectorsPanel, useSessionConnectors } from "./ConnectorsPanel";
import { useApp, useCtl } from "../../store";
import { fmtSecs } from "../transcript/util";
import { t, useLang, useSignal } from "../../hooks";
import { Button, Dialog, Menu, Popover, Spinner, Tooltip, cx, pushToast, type MenuItem } from "../ui";
import { act, query, useLocalEvent, useQuery } from "../sidebar/rpc";
import { emitLocal } from "../../bridge";
import { ContextIndicator } from "../header/ContextUsage";
import { ModelPicker } from "./ModelPicker";
import { useComposer, type Mode } from "./store";
import { QueueBand, type QueuedMsg } from "./QueueBand";
import "./composer.css";
import { phaseText } from "../panels/phase";

type Lang = "zh" | "en";
interface CItem { text: string; sub: string; args?: string; skill?: boolean; hint?: boolean; aliases?: string[] }

const MODES: Mode[] = ["Agent", "Ask", "Plan"];

function modeHint(lang: Lang, m: Mode) {
  return m === "Ask" ? t(lang, "只读：回答关于场景的问题，不修改场景", "Read-only: answers questions, never edits the scene")
    : m === "Plan" ? t(lang, "先生成可确认的执行计划，再动手", "Drafts a plan for you to approve first")
    : t(lang, "直接在 Houdini 里执行操作", "Acts directly in Houdini");
}

function placeholder(lang: Lang, m: Mode, running: boolean) {
  if (running) return t(lang, "Enter 发送 · Ctrl+Enter 排到之后", "Enter to send, Ctrl+Enter to queue for later");
  return m === "Ask" ? t(lang, "问一个关于场景的问题…（只读模式）", "Ask about the scene… (read-only)")
    : m === "Plan" ? t(lang, "描述目标，先生成可确认的执行计划…", "Describe the goal; a plan comes first…")
    : t(lang, "描述你想在场景里做的事…", "Describe what you want to do in the scene…");
}

const IMAGE_MAX_EDGE = 1568;   // 与后端一致：Claude 会把更大的图缩到这个尺寸

function fileToDataUrl(f: Blob): Promise<string> {
  return new Promise((res, rej) => {
    const r = new FileReader();
    r.onload = () => res(String(r.result));
    r.onerror = () => rej(r.error);
    r.readAsDataURL(f);
  });
}

/** 读取本地图片为 data URL；长边超过 IMAGE_MAX_EDGE 时先在页面里缩小，只把缩小后的图交给后端 */
async function readAsDataUrl(f: File): Promise<string> {
  let bmp: ImageBitmap | null = null;
  try {
    bmp = await createImageBitmap(f);
  } catch {
    return fileToDataUrl(f);
  }
  const k = IMAGE_MAX_EDGE / Math.max(bmp.width, bmp.height);
  if (k >= 1) {
    bmp.close();
    return fileToDataUrl(f);
  }
  const c = document.createElement("canvas");
  c.width = Math.round(bmp.width * k);
  c.height = Math.round(bmp.height * k);
  const g = c.getContext("2d");
  if (!g) {
    bmp.close();
    return fileToDataUrl(f);
  }
  g.imageSmoothingQuality = "high";
  g.drawImage(bmp, 0, 0, c.width, c.height);
  bmp.close();
  return f.type === "image/jpeg" ? c.toDataURL("image/jpeg", 0.9) : c.toDataURL("image/png");
}

export function Composer({ variant = "dock", autoFocus }: { variant?: "dock" | "home"; autoFocus?: boolean }) {
  const lang = useLang();
  const running = !!useCtl<boolean>("running");
  const stopping = !!useCtl<boolean>("stopping");
  const suggestion = (useCtl<string>("promptSuggestion") || "").trim();
  const imageCount = Number(useCtl<number>("imageCount")) || 0;
  const confirmMode = !!useCtl<boolean>("confirmMode");
  const { mode, setMode, draft, setDraft } = useComposer();
  const [text, setTextState] = useState(draft);
  const taRef = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [dragOver, setDragOver] = useState(false);
  const [preview, setPreview] = useState<string | null>(null);
  const [comp, setComp] = useState<{ trig: "@" | "/"; start: number; items: CItem[]; sel: number } | null>(null);
  const compRef = useRef(comp);
  compRef.current = comp;
  const cache = useRef<{ slash?: CItem[] }>({});
  const houdiniOn = useCtl<boolean>("houdiniConnected");
  useEffect(() => { cache.current.slash = undefined; }, [lang]);   // 斜杠命令说明跟着界面语言
  useSignal("nodePathsChanged", () => {
    const ta = taRef.current;
    if (ta && compRef.current?.trig === "@") updateCompleter(ta.value, ta.selectionStart);
  });

  const setText = useCallback((s: string) => {
    setTextState(s);
    setDraft(s);
  }, [setDraft]);

  const [imgs] = useQuery<string[]>("pendingImageUris", [], {
    initial: [], deps: [imageCount], map: (r) => (Array.isArray(r) ? r : []),
  });
  const [queued] = useQuery<QueuedMsg[]>("queuedPrompts", [], {
    initial: [], deps: [running], signals: ["queueChanged"], map: (r) => (Array.isArray(r) ? r : []),
  });

  // 自增高
  useLayoutEffect(() => {
    const ta = taRef.current;
    if (!ta) return;
    ta.style.height = "auto";
    const max = Math.round(window.innerHeight * 0.4);
    ta.style.height = Math.min(max, ta.scrollHeight) + "px";
    ta.style.overflowY = ta.scrollHeight > max ? "auto" : "hidden";
  }, [text]);

  useEffect(() => {
    if (autoFocus) taRef.current?.focus();
  }, [autoFocus]);

  const focusEnd = () => requestAnimationFrame(() => {
    const ta = taRef.current;
    if (!ta) return;
    ta.focus();
    ta.setSelectionRange(ta.value.length, ta.value.length);
  });

  const prefill = (s: string) => {
    if (mode !== "Agent") {
      act("setMode", "Agent").then((ok) => ok !== false && setMode("Agent"));
    }
    setText(String(s ?? ""));
    setComp(null);
    focusEnd();
  };
  useSignal("prefillComposer", prefill);

  // Esc：在窗口任意位置停止回复（有弹窗 / 菜单打开时让给它们关闭）
  useEffect(() => {
    if (variant !== "dock") return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || !running || stopping) return;
      if (document.querySelector('[role="dialog"], .ui-menu, .ui-popover')) return;
      if (e.target === taRef.current) return;   // 输入框里的 Esc 由 onKeyDown 处理（补全优先）
      e.preventDefault();
      act("stop");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [variant, running, stopping]);
  useLocalEvent("ui:prefill", (d) => prefill(typeof d === "string" ? d : d?.text || ""));
  useLocalEvent("ui:focus-composer", () => focusEnd());

  /* ---------- 发送 ---------- */

  /** 执行斜杠命令；后端返回要前端做的动作 / 要发出的文字 / 留在输入框的文字。 */
  const runSlash = async (cmd: string) => {
    const r = await act<{ ok: boolean; ui?: string; send?: string; keep?: string }>("runSlash", cmd).catch(() => null);
    if (!r || !r.ok) return false;
    const ui = r.ui || "";
    if (ui.startsWith("mode:")) {
      const m = ui.slice(5) as Mode;
      const ok = await act("setMode", m);
      if (ok !== false) setMode(m);
    } else if (ui === "open_palette") emitLocal("ui:open-palette", {});
    else if (ui === "toggle_find") emitLocal("ui:toggle-find", {});
    else if (ui === "open_tasks") emitLocal("ui:open-panel", { name: "tasks" });
    else if (ui === "open_panels") emitLocal("ui:open-panel", { name: "panels" });
    else if (ui === "open_watch") emitLocal("ui:open-panel", { name: "watch" });
    if (r.keep !== undefined) {
      setText(r.keep);
      requestAnimationFrame(() => { const ta = taRef.current; ta?.focus(); ta?.setSelectionRange(r.keep!.length, r.keep!.length); });
    } else setText("");
    if (r.send) await act("send", r.send);
    return true;
  };

  const submit = async (queue = false) => {
    const v = text;
    if (!v.trim()) {
      if (suggestion && !running) {
        // 空输入框按 Enter：直接发出预测的那句
        const ok = await act<boolean>("send", suggestion);
        if (ok !== false) setText("");
      }
      return;
    }
    setComp(null);
    if (v.trim().startsWith("/") && !queue && await query<boolean>("isSlashCommand", v.trim()).catch(() => false)) {
      await runSlash(v.trim());
      return;
    }
    if (queue && running) {
      await act("enqueuePrompt", v);
      setText("");
      return;
    }
    const ok = await act<boolean>("send", v);
    if (ok !== false) setText("");
  };

  /* ---------- 补全 ---------- */

  const loadItems = async (trig: "@" | "/", pref: string): Promise<CItem[]> => {
    const p = pref.toLowerCase();
    if (trig === "@") {
      // 后端立即返回缓存（不等 Houdini），场景节点在后台刷新，刷新完由 nodePathsChanged 再触发一次
      const nodes = (await query<string[]>("nodePaths").catch(() => [])) || [];
      const name = (n: string) => n.slice(n.lastIndexOf("/") + 1).toLowerCase();
      const head = nodes.filter((n) => name(n).startsWith(p));
      const rest = p ? nodes.filter((n) => !name(n).startsWith(p) && n.toLowerCase().includes(p)) : [];
      const hit = [...head, ...rest].slice(0, 30).map((n) => ({ text: n, sub: "" }));
      if (hit.length) return hit;
      const msg = !houdiniOn ? t(lang, "Houdini 未连接：连上后可在这里引用场景节点", "Houdini offline: connect it to reference scene nodes here")
        : nodes.length ? t(lang, "没有匹配的节点", "No matching nodes") : t(lang, "正在读取场景节点…", "Reading scene nodes…");
      return [{ text: "", sub: msg, hint: true }];
    }
    if (!cache.current.slash) {
      const r = await query<{ cmd: string; desc: string; args: string; kind: string; aliases: string[] }[]>("slashCommands").catch(() => []);
      cache.current.slash = (r || []).map((x) => ({ text: x.cmd, sub: x.desc, args: x.args, skill: x.kind === "skill", aliases: x.aliases || [] }));
    }
    const all = cache.current.slash;
    // 命令在前、Skill 在后；各组里先名字 / 别名前缀命中，再名字 / 说明包含
    const pre = (c: CItem) => c.text.slice(1).toLowerCase().startsWith(p) || (c.aliases || []).some((a) => a.startsWith(p));
    const has = (c: CItem) => c.text.toLowerCase().includes(p) || c.sub.toLowerCase().includes(p);
    const pick = (grp: CItem[]) => (p ? [...grp.filter(pre), ...grp.filter((c) => !pre(c) && has(c))] : grp);
    return [...pick(all.filter((c) => !c.skill)), ...pick(all.filter((c) => c.skill))];
  };

  const updateCompleter = async (value: string, pos: number) => {
    const before = value.slice(0, pos);
    const m = before.match(/(^|\s)([@/])([^\s@/]*)$/);
    if (!m) {
      setComp(null);
      return;
    }
    const trig = m[2] as "@" | "/";
    if (trig === "/" && before.slice(0, before.length - m[3].length - 1).trim() !== "") {
      // 斜杠命令只在输入开头触发（避免 /obj/... 路径误触发）
      setComp(null);
      return;
    }
    const items = await loadItems(trig, m[3]);
    if (taRef.current && taRef.current.value !== value) return;
    if (!items.length) setComp(null);
    else setComp({ trig, start: pos - m[3].length - 1, items, sel: 0 });
  };

  const applyCompletion = (val: string) => {
    if (!comp) return;
    const ta = taRef.current;
    const end = ta ? ta.selectionStart : text.length;
    if (comp.trig === "/") {
      const it = comp.items.find((x) => x.text === val);
      setComp(null);
      if (it?.args) {
        // 带参数的命令：先把命令名放进输入框，等用户填参数后 Enter
        const nv = val + " ";
        setText(nv);
        requestAnimationFrame(() => { ta?.focus(); ta?.setSelectionRange(nv.length, nv.length); });
        return;
      }
      setText(text.slice(0, comp.start) + text.slice(end));
      runSlash(val);
      return;
    }
    const nv = text.slice(0, comp.start) + val + " " + text.slice(end);
    setText(nv);
    setComp(null);
    const caret = comp.start + val.length + 1;
    requestAnimationFrame(() => {
      ta?.focus();
      ta?.setSelectionRange(caret, caret);
    });
  };

  const insertTrigger = (ch: "@" | "/") => {
    const ta = taRef.current;
    const pos = ta ? ta.selectionStart : text.length;
    const pre = text.slice(0, pos);
    const sep = pre && !/\s$/.test(pre) ? " " : "";
    const nv = ch === "/" ? ch + text : pre + sep + ch + text.slice(pos);
    const caret = ch === "/" ? 1 : pos + sep.length + 1;
    setText(nv);
    requestAnimationFrame(() => {
      ta?.focus();
      ta?.setSelectionRange(caret, caret);
      updateCompleter(nv, caret);
    });
  };

  /* ---------- 键盘 ---------- */

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
    if (comp && comp.items.length && !comp.items[0].hint) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const d = e.key === "ArrowDown" ? 1 : -1;
        setComp({ ...comp, sel: (comp.sel + d + comp.items.length) % comp.items.length });
        return;
      }
      if ((e.key === "Enter" && !e.shiftKey && !e.ctrlKey) || e.key === "Tab") {
        e.preventDefault();
        applyCompletion(comp.items[comp.sel].text);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setComp(null);
        return;
      }
    }
    if (e.key === "Tab" && !e.shiftKey && !text && suggestion) {
      // Tab：把预测的那句填进输入框（可以再改）
      e.preventDefault();
      setText(suggestion);
      requestAnimationFrame(() => { const ta = taRef.current; ta?.setSelectionRange(suggestion.length, suggestion.length); });
      return;
    }
    if (e.key === "Escape" && running && !stopping) {
      // Claude 语义：有未读消息时先收回到输入框，再按一次才停止（后端 stop 处理）
      e.preventDefault();
      act("stop");
      return;
    }
    if (e.key === "Enter") {
      if (e.shiftKey) return;
      e.preventDefault();
      if (e.ctrlKey || e.metaKey) submit(running);
      else submit(false);
    }
  };

  /* ---------- 图片 ---------- */

  const attachFiles = async (files: File[]) => {
    const imgsF = files.filter((f) => /^image\//.test(f.type) || /\.(png|jpe?g|webp|bmp|gif)$/i.test(f.name));
    if (!imgsF.length) return;
    for (const f of imgsF) {
      try {
        act("attachImage", await readAsDataUrl(f));
      } catch {
        pushToast(t(lang, "读取图片失败", "Could not read image"), "error");
      }
    }
  };

  // 截图、网页里复制的图片、资源管理器里复制的图片文件，Chromium 都给成 clipboardData.files；
  // 直接读文件内容，和拖拽走同一条路（后端读剪贴板只认位图，复制文件时会说没有图片）
  const pasteImages = (d: DataTransfer | null) => {
    const files = Array.from(d?.files || []).filter((f) => /^image\//.test(f.type) || /\.(png|jpe?g|webp|bmp|gif)$/i.test(f.name));
    if (files.length) { attachFiles(files); return true; }
    if (Array.from(d?.items || []).some((i) => i.type.startsWith("image/"))) { act("pasteImage"); return true; }
    return false;
  };
  const onPaste = (e: React.ClipboardEvent) => {
    if (pasteImages(e.clipboardData)) e.preventDefault();
  };

  // 焦点不在任何输入框时（刚点过消息区等）按 Ctrl+V，图片也贴到这里
  useEffect(() => {
    if (variant !== "dock") return;
    const onWinPaste = (e: ClipboardEvent) => {
      if (e.defaultPrevented) return;
      const el = e.target as HTMLElement | null;
      if (el && (el.closest("input, textarea, [contenteditable=''], [contenteditable='true']"))) return;
      if (document.querySelector('[role="dialog"]')) return;
      if (pasteImages(e.clipboardData)) { e.preventDefault(); focusEnd(); }
    };
    window.addEventListener("paste", onWinPaste);
    return () => window.removeEventListener("paste", onWinPaste);
  });

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    const uris = (e.dataTransfer.getData("text/uri-list") || "").split(/\r?\n/).filter((u) => u && !u.startsWith("#"));
    const fileUris = uris.filter((u) => u.startsWith("file:"));
    if (fileUris.length) {
      fileUris.forEach((u) => act("attachImage", u));
      return;
    }
    attachFiles(Array.from(e.dataTransfer.files || []));
  };

  /* ---------- 渲染 ---------- */

  const canSend = text.trim().length > 0;
  const plusItems: MenuItem[] = [
    { key: "img", label: t(lang, "添加图片…", "Add images…"), icon: <ImageIcon />, onSelect: () => fileRef.current?.click() },
    { key: "paste", label: t(lang, "粘贴剪贴板图片", "Paste image from clipboard"), icon: <ClipboardPaste />, shortcut: "Ctrl+V",
      onSelect: () => act("pasteImage") },
    ...(imageCount > 0 ? [{ key: "clear", label: t(lang, `移除全部图片（${imageCount}）`, `Remove all images (${imageCount})`), icon: <Trash2 />,
      onSelect: () => act("clearImages") }] : []),
    { key: "sep", label: "", separator: true },
    { key: "at", label: t(lang, "引用节点路径", "Reference a node path"), icon: <AtSign />, hint: "@", onSelect: () => insertTrigger("@") },
    { key: "slash", label: t(lang, "斜杠命令", "Slash commands"), icon: <Slash />, hint: "/", onSelect: () => insertTrigger("/") },
  ];

  return (
    <div className={cx("cp", `cp-${variant}`)}>
      <div className="cp-col">
        {variant === "dock" && <PendingBar lang={lang} />}
        {variant === "dock" && <StatusLine lang={lang} />}
        <QueueBand lang={lang} items={queued} running={running} />

        <div className={cx("cp-card", dragOver && "is-drag", queued.length > 0 && "has-band")}
          onDragOver={(e) => {
            if (Array.from(e.dataTransfer.types).includes("Files") || Array.from(e.dataTransfer.types).includes("text/uri-list")) {
              e.preventDefault();
              setDragOver(true);
            }
          }}
          onDragLeave={(e) => {
            if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragOver(false);
          }}
          onDrop={onDrop}
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) {
              e.preventDefault();
              taRef.current?.focus();
            }
          }}>
          {imgs.length > 0 && (
            <div className="cp-thumbs">
              {imgs.map((u, i) => (
                <div key={i} className="cp-thumb">
                  <img src={u} alt="" onClick={() => setPreview(u)} />
                  <button className="cp-thumb-x" aria-label={t(lang, "移除图片", "Remove image")} onClick={() => act("removeImage", i)}><X /></button>
                </div>
              ))}
            </div>
          )}
          {suggestion && !running && !text && (
            <span className="cp-suggest-hint">{t(lang, "Tab 填入 · Enter 发送", "Tab to fill · Enter to send")}</span>
          )}
          <textarea ref={taRef} className={cx("cp-input", suggestion && !running && !text && "has-suggestion")} rows={1} value={text}
            placeholder={suggestion && !running ? suggestion : placeholder(lang, mode, running)}
            onChange={(e) => {
              if (suggestion && e.target.value && e.target.value !== suggestion) act("dismissSuggestion");
              setText(e.target.value);
              updateCompleter(e.target.value, e.target.selectionStart);
            }}
            onKeyDown={onKeyDown}
            onPaste={onPaste}
            onBlur={() => window.setTimeout(() => setComp(null), 150)} />

          <div className="cp-bar">
            <div className="cp-bar-l">
              <PlusMenu lang={lang} items={plusItems} badge={imageCount} />
              <ModeMenu lang={lang} mode={mode} onPick={(m) => act("setMode", m).then((ok) => ok !== false && setMode(m))} />
              <Tooltip label={confirmMode
                ? t(lang, "修改 Houdini 场景前会先询问确认（点击切换）", "Asks before changing the Houdini scene (click to toggle)")
                : t(lang, "自动执行场景工具（点击开启执行前确认）", "Runs scene tools automatically (click to ask first)")}>
                <button className={cx("cp-pill", "cp-toggle", confirmMode && "is-on")} onClick={() => act("setConfirmMode", !confirmMode)}>
                  {confirmMode ? <ShieldCheck /> : <ShieldOff />}
                  <span className="cp-hide-sm">{confirmMode ? t(lang, "执行前确认", "Ask first") : t(lang, "跳过确认", "Auto-run")}</span>
                </button>
              </Tooltip>
            </div>
            <div className="cp-bar-r">
              <Tooltip label={t(lang, "语音听写（Win+H）", "Voice dictation (Win+H)")}>
                <button className="cp-icon" aria-label={t(lang, "语音听写", "Dictation")}
                  onClick={() => { taRef.current?.focus(); act("triggerVoiceDictation"); }}>
                  <Mic />
                </button>
              </Tooltip>
              <ModelPicker />
              {variant === "dock" && <ContextIndicator showText={false} placement="top-end" />}
              <SendButton lang={lang} running={running} stopping={stopping} canSend={canSend}
                onSend={() => submit(false)} onStop={() => act("stop")} />
            </div>
          </div>
        </div>
        {variant === "dock" && (
          <div className="cp-foot">
            {running
              ? t(lang, "Enter 发送，模型下一步读到 · Ctrl+Enter 排到之后 · Esc 停止", "Enter sends (read at the next step) · Ctrl+Enter queues · Esc stops")
              : t(lang, "Agent 可能会出错，修改场景前请留意确认。", "The agent can make mistakes. Review scene changes.")}
          </div>
        )}
      </div>

      {comp && (
        <CompleterPopover key={comp.trig + comp.items.length} anchor={taRef.current} comp={comp} onPick={applyCompletion}
          onHover={(i) => setComp({ ...comp, sel: i })} />
      )}

      <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp,image/bmp,image/gif" multiple hidden
        onChange={(e) => {
          attachFiles(Array.from(e.target.files || []));
          e.target.value = "";
        }} />

      <Dialog open={!!preview} onClose={() => setPreview(null)} width="auto" className="cp-preview">
        {preview && <img src={preview} alt="" />}
      </Dialog>
    </div>
  );
}

/* ---------- 子组件 ---------- */

function PlusMenu({ lang, items, badge }: { lang: Lang; items: MenuItem[]; badge: number }) {
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState<"main" | "conn">("main");
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const { data: conns } = useSessionConnectors(open);
  const on = conns.filter((c) => c.enabled_in_session && c.status === "connected").length;
  const close = () => { setOpen(false); setPage("main"); };
  const all: MenuItem[] = [
    ...items,
    { key: "sep-conn", label: "", separator: true },
    { key: "conn", label: t(lang, "连接器", "Connectors"), icon: <Plug />, submenu: true,
      hint: conns.length ? `${on}/${conns.length}` : undefined,
      onSelect: () => { setOpen(true); setPage("conn"); } },
  ];
  return (
    <>
      <Tooltip label={t(lang, "添加图片、节点引用、连接器…", "Add images, node refs, connectors…")}>
        <button className={cx("cp-icon", "cp-plus", open && "is-open", badge > 0 && "has-badge")}
          aria-label={t(lang, "添加", "Add")}
          onClick={(e) => { setAnchor(e.currentTarget); setPage("main"); setOpen((o) => !o); }}>
          <Plus />
          {badge > 0 && <span className="cp-badge">{badge}</span>}
        </button>
      </Tooltip>
      <Popover open={open} onClose={close} anchor={anchor} placement="top-start">
        {page === "conn"
          ? <ConnectorsPanel lang={lang} onBack={() => setPage("main")} onClose={close} />
          : <Menu items={all} onClose={close} />}
      </Popover>
    </>
  );
}

function ModeMenu({ lang, mode, onPick }: { lang: Lang; mode: Mode; onPick: (m: Mode) => void }) {
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const items: MenuItem[] = MODES.map((m) => ({
    key: m, label: m, hint: modeHint(lang, m), checked: m === mode, onSelect: () => onPick(m),
  }));
  return (
    <>
      <button className={cx("cp-pill", "cp-mode", mode !== "Agent" && "is-alt", open && "is-open")}
        onClick={(e) => { setAnchor(e.currentTarget); setOpen((o) => !o); }}>
        <span>{mode}</span>
        <ChevronDown className="cp-chev" />
      </button>
      <Popover open={open} onClose={() => setOpen(false)} anchor={anchor} placement="top-start" className="cp-mode-pop">
        <Menu items={items} onClose={() => setOpen(false)} />
      </Popover>
    </>
  );
}

function SendButton({ lang, running, stopping, canSend, onSend, onStop }: {
  lang: Lang; running: boolean; stopping: boolean; canSend: boolean; onSend: () => void; onStop: () => void;
}) {
  if (running) {
    return (
      <div className="cp-send-group">
        {canSend && (
          <Tooltip label={t(lang, "发送：模型下一步读到", "Send: read at the next step")} shortcut="Enter">
            <button className="cp-send is-steer" aria-label={t(lang, "发送", "Send")} onClick={onSend}><ArrowUp /></button>
          </Tooltip>
        )}
        <Tooltip label={stopping ? t(lang, "正在停止…", "Stopping…") : t(lang, "停止回复", "Stop response")} shortcut={stopping ? undefined : "Esc"}>
          <button className={cx("cp-send", "is-stop", stopping && "is-stopping")} disabled={stopping}
            aria-label={t(lang, "停止回复", "Stop response")} onClick={onStop}>
            {stopping ? <Spinner size={14} /> : <Square />}
          </button>
        </Tooltip>
      </div>
    );
  }
  return (
    <Tooltip label={t(lang, "发送", "Send")} shortcut="Enter">
      <button className="cp-send" disabled={!canSend} aria-label={t(lang, "发送", "Send")} onClick={onSend}><ArrowUp /></button>
    </Tooltip>
  );
}

function CompleterPopover({ anchor, comp, onPick, onHover }: {
  anchor: HTMLElement | null; comp: { trig: "@" | "/"; items: CItem[]; sel: number };
  onPick: (v: string) => void; onHover: (i: number) => void;
}) {
  const lang = useLang();
  const listRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = listRef.current?.querySelector(".is-sel") as HTMLElement | null;
    el?.scrollIntoView({ block: "nearest" });
  }, [comp.sel]);
  return (
    <Popover open onClose={() => {}} anchor={anchor} placement="top-start" className="cp-comp">
      <div className="cp-comp-head">
        {comp.trig === "@" ? t(lang, "节点路径", "Node paths") : t(lang, "命令", "Commands")}
        <span>↑↓ · Enter / Tab</span>
      </div>
      <div ref={listRef} className="cp-comp-list">
        {comp.items.map((it, i) => (
          <Fragment key={it.text || i}>
          {comp.trig === "/" && it.skill && (i === 0 || !comp.items[i - 1].skill) && (
            <div className="cp-comp-group">Skill</div>
          )}
          <button className={cx("cp-comp-item", i === comp.sel && !it.hint && "is-sel", it.hint && "is-hint")}
            onMouseDown={(e) => { e.preventDefault(); if (!it.hint) onPick(it.text); }}
            onMouseEnter={() => onHover(i)}>
            <span className="cp-comp-text">{it.text}{it.args && <i className="cp-comp-args"> {it.args}</i>}</span>
            {it.sub && <span className="cp-comp-sub">{it.sub}</span>}
          </button>
          </Fragment>
        ))}
      </div>
    </Popover>
  );
}

/** 这一轮开始的时刻：最后一条助手消息的 ts（Controller 开跑时写入） */
function useTurnStart(): number {
  return useApp((s) => {
    for (let i = s.rows.length - 1; i >= 0; i--) {
      const r = s.rows[i];
      if (r?.type === "ai") return Number(r.payload?.ts) || 0;
    }
    return 0;
  });
}

/** 这一轮已经运行了多久，每秒刷新 */
function Elapsed({ since, lang }: { since: number; lang: Lang }) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(id);
  }, []);
  return <span className="cp-status-time">{fmtSecs(Math.max(0, now - since), lang)}</span>;
}

function StatusLine({ lang }: { lang: Lang }) {
  const phase = useCtl<string>("statusPhase") || "";
  const stopping = !!useCtl<boolean>("stopping");
  const running = !!useCtl<boolean>("running");
  const since = useTurnStart();
  if (!phase && !stopping && !running) return null;
  let label: ReactNode = "";
  if (stopping) label = t(lang, "正在停止…", "Stopping…");
  else if (phase.startsWith("tool:")) label = <><span className="cp-status-tool">{phase.slice(5)}</span> …</>;
  else label = phaseText(phase, lang);
  return (
    <div className="cp-status">
      <span className="cp-status-dot" />
      <span>{label}</span>
      {running && since > 0 && <Elapsed since={since} lang={lang} />}
    </div>
  );
}

function PendingBar({ lang }: { lang: Lang }) {
  const n = Number(useCtl<number>("pendingOps")) || 0;
  if (n <= 0) return null;
  return (
    <div className="cp-pending">
      <span>{n} {t(lang, "个场景操作待确认", n === 1 ? "scene operation pending" : "scene operations pending")}</span>
      <Button size="sm" variant="ghost" onClick={() => act("undoAll")}>{t(lang, "全部撤销", "Undo all")}</Button>
      <Button size="sm" variant="secondary" onClick={() => act("keepAll")}>{t(lang, "全部保留", "Keep all")}</Button>
    </div>
  );
}
