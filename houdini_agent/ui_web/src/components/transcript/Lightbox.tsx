// 图片查看器：缩放（滚轮 / 双击 / 按钮 / 快捷键）、拖动平移、整个对话里的图片前后切换和缩略图条、
// 旋转翻转、背景切换，以及复制图片、另存为、默认程序打开、在文件夹中显示、复制路径、添加到输入框。
// 打开时独占键盘：所有按键在捕获阶段处理并截断，Esc 只关闭查看器，不会传到输入框去停止任务。
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { MouseEvent as ReactMouseEvent, PointerEvent as ReactPointerEvent, WheelEvent as ReactWheelEvent } from "react";
import { createPortal } from "react-dom";
import {
  ChevronLeft, ChevronRight, Copy, Download, ExternalLink, FlipHorizontal2, FlipVertical2, FolderOpen,
  Grid2x2, ImagePlus, Keyboard, Link2, Maximize2, MoreHorizontal, RotateCcw, RotateCw, X, ZoomIn, ZoomOut,
} from "lucide-react";
import { IconButton, Menu, Spinner, cx, pushToast } from "../ui";
import type { MenuItem } from "../ui";
import { rpc, rpcSafe } from "../dialogs/rpc";
import { t, useLang } from "../../hooks";

type Gallery = { srcs: string[]; index: number };
type Info = { name: string; path: string; bytes: number; exists: boolean };
type Bg = "checker" | "dark" | "light";

let setter: ((g: Gallery | null) => void) | null = null;

/** 对话里所有可放大的图片（带 data-lightbox 的 <img>），按页面顺序、去重 */
function conversationImages(): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  document.querySelectorAll<HTMLImageElement>("img[data-lightbox]").forEach((el) => {
    const s = el.getAttribute("src") || "";
    if (s && !seen.has(s)) { seen.add(s); out.push(s); }
  });
  return out;
}

/** 打开大图。点的那张如果在对话里，就能在整个对话的图片间前后切换；否则只在传入的这组里切换。 */
export function openLightbox(srcs: string[], index = 0) {
  if (!srcs.length) return;
  const i = Math.max(0, Math.min(index, srcs.length - 1));
  const all = conversationImages();
  const at = all.indexOf(srcs[i]);
  setter?.(at >= 0 ? { srcs: all, index: at } : { srcs, index: i });
}

const MIN_SCALE = 0.05;
const MAX_SCALE = 32;
const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v));

function fmtBytes(n: number) {
  if (!n) return "";
  if (n < 1024) return n + " B";
  if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
  return (n / 1024 / 1024).toFixed(2) + " MB";
}

export function LightboxHost() {
  const [g, setG] = useState<Gallery | null>(null);
  useEffect(() => {
    setter = setG;
    return () => { setter = null; };
  }, []);
  if (!g) return null;
  return createPortal(<Viewer gallery={g} setGallery={setG} />, document.body);
}

function Viewer({ gallery, setGallery }: { gallery: Gallery; setGallery: (g: Gallery | null) => void }) {
  const L = useLang();
  const { srcs, index } = gallery;
  const src = srcs[index];
  const many = srcs.length > 1;

  const rootRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const stripRef = useRef<HTMLDivElement>(null);
  const [nat, setNat] = useState<{ w: number; h: number } | null>(null);
  const [failed, setFailed] = useState(false);
  const [stage, setStage] = useState({ w: 0, h: 0 });
  const [view, setView] = useState({ scale: 1, x: 0, y: 0 });
  const [fit, setFit] = useState(true);         // 适应窗口：窗口大小变化、旋转时跟着重算
  const { scale } = view;
  const [rot, setRot] = useState(0);
  const [flipH, setFlipH] = useState(false);
  const [flipV, setFlipV] = useState(false);
  const [bg, setBg] = useState<Bg>(() => (localStorage.getItem("ha.lightbox.bg") as Bg) || "checker");
  const [info, setInfo] = useState<Info | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number } | null>(null);
  const [help, setHelp] = useState(false);
  const [dragging, setDragging] = useState(false);
  const drag = useRef<{ id: number; sx: number; sy: number; ox: number; oy: number; moved: boolean; onImg: boolean } | null>(null);

  const close = useCallback(() => setGallery(null), [setGallery]);
  const go = useCallback((i: number) => {
    if (i >= 0 && i < srcs.length && i !== index) setGallery({ srcs, index: i });
  }, [srcs, index, setGallery]);

  // 打开时接管焦点，关闭时还给原来的元素（输入框不会收到查看器里的按键）
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    rootRef.current?.focus();
    return () => prev?.focus?.();
  }, []);

  // 换图：重置视图、取文件信息
  useEffect(() => {
    setNat(null); setFailed(false); setFit(true); setRot(0); setFlipH(false); setFlipV(false);
    setInfo(null);
    let alive = true;
    rpcSafe<Info | null>(null, "imageInfo", src).then((r) => alive && setInfo(r));
    return () => { alive = false; };
  }, [src]);

  useLayoutEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setStage({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    setStage({ w: el.clientWidth, h: el.clientHeight });
    return () => ro.disconnect();
  }, []);

  const quarter = ((rot % 360) + 360) % 180 === 90;
  const fitScale = useMemo(() => {
    if (!nat || !stage.w || !stage.h) return 1;
    const w = quarter ? nat.h : nat.w;
    const h = quarter ? nat.w : nat.h;
    return Math.min(1, (stage.w - 48) / w, (stage.h - 48) / h);
  }, [nat, stage, quarter]);
  useEffect(() => {
    if (fit) setView({ scale: fitScale, x: 0, y: 0 });
  }, [fit, fitScale]);

  // 以舞台上的某一点为中心缩放（滚轮 / 双击 / 快捷键以中心为准）
  const zoomTo = useCallback((next: number, px = 0, py = 0) => {
    const ns = clamp(next, MIN_SCALE, MAX_SCALE);
    setFit(false);
    setView((v) => ({ scale: ns, x: px - (px - v.x) * (ns / v.scale), y: py - (py - v.y) * (ns / v.scale) }));
  }, []);
  const zoomBy = useCallback((f: number, px = 0, py = 0) => zoomTo(scale * f, px, py), [scale, zoomTo]);
  const fitView = useCallback(() => { setFit(true); setView((v) => ({ ...v, x: 0, y: 0 })); }, []);
  const actual = useCallback(() => zoomTo(1), [zoomTo]);
  const rel = (cx_: number, cy_: number) => {
    const r = stageRef.current!.getBoundingClientRect();
    return [cx_ - r.left - r.width / 2, cy_ - r.top - r.height / 2] as const;
  };

  /* ---------------- 文件动作 ---------------- */
  const doCopy = useCallback(() => { rpc("copyImage", src).catch((e) => pushToast(String(e?.message || e), "error")); }, [src]);
  const doSave = useCallback(() => { rpc("saveImageAs", src).catch((e) => pushToast(String(e?.message || e), "error")); }, [src]);
  const doOpen = useCallback(() => { rpc("openImageExternal", src).catch(() => undefined); }, [src]);
  const doReveal = useCallback(() => { rpc("revealImage", src).catch(() => undefined); }, [src]);
  const doCopyPath = useCallback(() => {
    if (info?.path) rpc("copyToClipboard", info.path).catch(() => undefined);
  }, [info]);
  const doAttach = useCallback(async () => {
    // 当前模型不支持看图时后端会提示并忽略；这里按输入框里的图片数有没有变化来确认结果
    const before = await rpcSafe<unknown[]>([], "pendingImageUris");
    await rpc("attachImage", src).catch(() => undefined);
    const after = await rpcSafe<unknown[]>([], "pendingImageUris");
    if (after.length > before.length) pushToast(t(L, "已添加到输入框", "Added to the message box"), "ok");
  }, [src, L]);
  const cycleBg = useCallback(() => {
    setBg((b) => {
      const n: Bg = b === "checker" ? "dark" : b === "dark" ? "light" : "checker";
      localStorage.setItem("ha.lightbox.bg", n);
      return n;
    });
  }, []);
  const rotate = useCallback((d: number) => { setRot((r) => r + d); setFit(true); }, []);

  /* ---------------- 键盘（捕获阶段独占） ---------------- */
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const mod = e.ctrlKey || e.metaKey;
      const k = e.key;
      let handled = true;
      if (k === "Escape") {
        if (menu) setMenu(null);
        else if (help) setHelp(false);
        else close();
      } else if (mod && (k === "c" || k === "C")) doCopy();
      else if (mod && (k === "s" || k === "S")) doSave();
      else if (mod && (k === "o" || k === "O")) doOpen();
      else if (mod) handled = false;
      else if (k === "ArrowLeft" || k === "PageUp") go(index - 1);
      else if (k === "ArrowRight" || k === "PageDown" || k === " ") go(index + 1);
      else if (k === "Home") go(0);
      else if (k === "End") go(srcs.length - 1);
      else if (k === "+" || k === "=") zoomBy(1.25);
      else if (k === "-" || k === "_") zoomBy(0.8);
      else if (k === "0") fitView();
      else if (k === "1") actual();
      else if (k === "r") rotate(90);
      else if (k === "R") rotate(-90);
      else if (k === "h" || k === "H") setFlipH((v) => !v);
      else if (k === "v" || k === "V") setFlipV((v) => !v);
      else if (k === "b" || k === "B") cycleBg();
      else if (k === "?") setHelp((v) => !v);
      else if (k === "Tab") handled = false;
      if (handled) { e.preventDefault(); e.stopPropagation(); }
      else if (k !== "Tab") e.stopPropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [menu, help, close, doCopy, doSave, doOpen, go, index, srcs.length, zoomBy, fitView, actual, rotate, cycleBg]);

  // 缩略图条跟着当前图滚动
  useEffect(() => {
    stripRef.current?.querySelector<HTMLElement>(".is-current")?.scrollIntoView({ block: "nearest", inline: "center" });
  }, [index]);

  /* ---------------- 鼠标 ---------------- */
  const onWheel = (e: ReactWheelEvent) => {
    if (!nat) return;
    const [px, py] = rel(e.clientX, e.clientY);
    zoomBy(Math.exp(-e.deltaY * 0.0015), px, py);
  };
  const onPointerDown = (e: ReactPointerEvent) => {
    if (e.button !== 0) return;
    setMenu(null);
    const onImg = (e.target as HTMLElement).tagName === "IMG";
    drag.current = { id: e.pointerId, sx: e.clientX, sy: e.clientY, ox: view.x, oy: view.y, moved: false, onImg };
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
  };
  const onPointerMove = (e: ReactPointerEvent) => {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    const dx = e.clientX - d.sx, dy = e.clientY - d.sy;
    if (!d.moved && Math.hypot(dx, dy) < 4) return;
    if (!d.moved) { d.moved = true; setDragging(true); }
    setFit(false);
    setView((v) => ({ ...v, x: d.ox + dx, y: d.oy + dy }));
  };
  const onPointerUp = (e: ReactPointerEvent) => {
    const d = drag.current;
    drag.current = null;
    setDragging(false);
    // 点图片外的空白处（没拖动）关闭
    if (d && !d.moved && !d.onImg && e.button === 0) close();
  };
  const onDoubleClick = (e: ReactMouseEvent) => {
    if (!nat) return;
    const [px, py] = rel(e.clientX, e.clientY);
    if (fit || Math.abs(scale - fitScale) < 0.001) zoomTo(Math.max(1, fitScale * 2), px, py);
    else fitView();
  };
  const onContextMenu = (e: ReactMouseEvent) => {
    e.preventDefault();
    setMenu({ x: e.clientX, y: e.clientY });
  };

  const hasPath = !!info?.path;
  const items: MenuItem[] = [
    { key: "copy", label: t(L, "复制图片", "Copy image"), icon: <Copy size={14} />, shortcut: "Ctrl+C", onSelect: doCopy },
    { key: "save", label: t(L, "另存为…", "Save as…"), icon: <Download size={14} />, shortcut: "Ctrl+S", onSelect: doSave },
    { key: "attach", label: t(L, "添加到输入框", "Add to message box"), icon: <ImagePlus size={14} />, onSelect: doAttach },
    { key: "s1", label: "", separator: true },
    { key: "open", label: t(L, "用默认程序打开", "Open with default app"), icon: <ExternalLink size={14} />, shortcut: "Ctrl+O", onSelect: doOpen },
    { key: "reveal", label: t(L, "在文件夹中显示", "Show in folder"), icon: <FolderOpen size={14} />, disabled: !hasPath, onSelect: doReveal },
    { key: "path", label: t(L, "复制文件路径", "Copy file path"), icon: <Link2 size={14} />, disabled: !hasPath, onSelect: doCopyPath },
    { key: "s2", label: "", separator: true },
    { key: "rcw", label: t(L, "向右旋转", "Rotate right"), icon: <RotateCw size={14} />, shortcut: "R", onSelect: () => rotate(90) },
    { key: "rccw", label: t(L, "向左旋转", "Rotate left"), icon: <RotateCcw size={14} />, shortcut: "Shift+R", onSelect: () => rotate(-90) },
    { key: "fh", label: t(L, "水平翻转", "Flip horizontally"), icon: <FlipHorizontal2 size={14} />, shortcut: "H", checked: flipH, onSelect: () => setFlipH((v) => !v) },
    { key: "fv", label: t(L, "垂直翻转", "Flip vertically"), icon: <FlipVertical2 size={14} />, shortcut: "V", checked: flipV, onSelect: () => setFlipV((v) => !v) },
  ];

  // 翻转放在旋转外层：旋转后按 H 仍是屏幕上的左右翻转
  const transform = `translate(-50%, -50%) translate(${view.x}px, ${view.y}px) scale(${flipH ? -1 : 1}, ${flipV ? -1 : 1}) rotate(${rot}deg) scale(${scale})`;
  const pct = Math.round(scale * 100);
  const dims = nat ? `${nat.w} × ${nat.h}` : "";

  return (
    <div ref={rootRef} className={cx("lb", `lb-bg-${bg}`)} role="dialog" aria-modal="true" tabIndex={-1}
      aria-label={t(L, "图片查看器", "Image viewer")}>
      <div className="lb-top">
        <div className="lb-info">
          <span className="lb-name" title={info?.path || ""}>{info?.name || " "}</span>
          <span className="lb-meta">
            {[dims, fmtBytes(info?.bytes || 0), many ? `${index + 1} / ${srcs.length}` : ""].filter(Boolean).join("  ·  ")}
          </span>
        </div>
        <div className="lb-top-actions">
          <IconButton icon={<Copy />} label={t(L, "复制图片", "Copy image")} shortcut="Ctrl+C" side="bottom" onClick={doCopy} />
          <IconButton icon={<Download />} label={t(L, "另存为", "Save as")} shortcut="Ctrl+S" side="bottom" onClick={doSave} />
          <IconButton icon={<MoreHorizontal />} label={t(L, "更多", "More")} side="bottom"
            onClick={(e) => { const r = (e.currentTarget as HTMLElement).getBoundingClientRect(); setMenu(menu ? null : { x: r.right - 220, y: r.bottom + 6 }); }} />
          <IconButton icon={<X />} label={t(L, "关闭", "Close")} shortcut="Esc" side="bottom" onClick={close} />
        </div>
      </div>

      <div ref={stageRef} className={cx("lb-stage", dragging && "is-dragging", !fit && "is-zoomed")}
        onWheel={onWheel} onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp}
        onPointerCancel={() => { drag.current = null; setDragging(false); }}
        onDoubleClick={onDoubleClick} onContextMenu={onContextMenu}>
        {!nat && !failed && <div className="lb-status"><Spinner size={18} /></div>}
        {failed && <div className="lb-status">{t(L, "图片加载失败", "Could not load the image")}</div>}
        <img key={src} src={src} alt="" draggable={false}
          className={cx("lb-img", scale >= 2 && "is-pixel")}
          style={{ transform, visibility: nat ? "visible" : "hidden", width: nat?.w, height: nat?.h }}
          onLoad={(e) => { const im = e.currentTarget; setNat({ w: im.naturalWidth || 1, h: im.naturalHeight || 1 }); }}
          onError={() => setFailed(true)} />
        {many && index > 0 && (
          <button className="lb-nav lb-prev" aria-label={t(L, "上一张", "Previous")} onPointerDown={(e) => e.stopPropagation()}
            onClick={() => go(index - 1)}><ChevronLeft size={22} /></button>
        )}
        {many && index < srcs.length - 1 && (
          <button className="lb-nav lb-next" aria-label={t(L, "下一张", "Next")} onPointerDown={(e) => e.stopPropagation()}
            onClick={() => go(index + 1)}><ChevronRight size={22} /></button>
        )}
      </div>

      <div className="lb-bottom">
        <div className="lb-toolbar">
          <IconButton icon={<ZoomOut />} label={t(L, "缩小", "Zoom out")} shortcut="-" onClick={() => zoomBy(0.8)} disabled={!nat || scale <= MIN_SCALE} />
          <button className="lb-pct" onClick={fit ? actual : fitView} disabled={!nat}
            title={fit ? t(L, "实际大小 (1)", "Actual size (1)") : t(L, "适应窗口 (0)", "Fit to window (0)")}>{pct}%</button>
          <IconButton icon={<ZoomIn />} label={t(L, "放大", "Zoom in")} shortcut="+" onClick={() => zoomBy(1.25)} disabled={!nat || scale >= MAX_SCALE} />
          <IconButton icon={<Maximize2 />} label={t(L, "适应窗口", "Fit to window")} shortcut="0" active={fit} onClick={fitView} disabled={!nat} />
          <span className="lb-sep" />
          <IconButton icon={<RotateCcw />} label={t(L, "向左旋转", "Rotate left")} shortcut="Shift+R" onClick={() => rotate(-90)} />
          <IconButton icon={<RotateCw />} label={t(L, "向右旋转", "Rotate right")} shortcut="R" onClick={() => rotate(90)} />
          <IconButton icon={<FlipHorizontal2 />} label={t(L, "水平翻转", "Flip horizontally")} shortcut="H" active={flipH} onClick={() => setFlipH((v) => !v)} />
          <span className="lb-sep" />
          <IconButton icon={<Grid2x2 />} label={t(L, "切换背景（透明格 / 深 / 浅）", "Background (checker / dark / light)")} shortcut="B" onClick={cycleBg} />
          <IconButton icon={<Keyboard />} label={t(L, "快捷键", "Shortcuts")} shortcut="?" active={help} onClick={() => setHelp((v) => !v)} />
        </div>
        {many && (
          <div ref={stripRef} className="lb-strip">
            {srcs.map((s, i) => (
              <button key={s + i} className={cx("lb-thumb", i === index && "is-current")} onClick={() => go(i)}
                aria-label={`${i + 1} / ${srcs.length}`}>
                <img src={s} alt="" loading="lazy" decoding="async" draggable={false} />
              </button>
            ))}
          </div>
        )}
      </div>

      {help && (
        <div className="lb-help" onPointerDown={(e) => e.stopPropagation()}>
          {([
            ["← →  /  Space", t(L, "上一张 / 下一张", "Previous / next")],
            ["Home  End", t(L, "第一张 / 最后一张", "First / last")],
            [t(L, "滚轮  + −", "Wheel  + −"), t(L, "缩放（以鼠标位置为中心）", "Zoom (around the pointer)")],
            [t(L, "拖动", "Drag"), t(L, "平移", "Pan")],
            [t(L, "双击", "Double-click"), t(L, "放大 / 适应窗口", "Zoom in / fit")],
            ["0  /  1", t(L, "适应窗口 / 实际大小", "Fit / actual size")],
            ["R  Shift+R", t(L, "向右 / 向左旋转", "Rotate right / left")],
            ["H  V", t(L, "水平 / 垂直翻转", "Flip horizontal / vertical")],
            ["B", t(L, "切换背景", "Background")],
            ["Ctrl+C  Ctrl+S  Ctrl+O", t(L, "复制 / 另存为 / 默认程序打开", "Copy / save as / open")],
            [t(L, "右键", "Right-click"), t(L, "更多操作", "More actions")],
            ["Esc", t(L, "关闭", "Close")],
          ] as const).map(([k, v]) => (
            <div key={k} className="lb-help-row"><kbd className="ui-kbd">{k}</kbd><span>{v}</span></div>
          ))}
        </div>
      )}

      {menu && <ContextMenu x={menu.x} y={menu.y} items={items} onClose={() => setMenu(null)} />}
    </div>
  );
}

function ContextMenu({ x, y, items, onClose }: { x: number; y: number; items: MenuItem[]; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const [xy, setXy] = useState({ left: x, top: y });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    setXy({ left: clamp(x, 8, window.innerWidth - r.width - 8), top: clamp(y, 8, window.innerHeight - r.height - 8) });
  }, [x, y]);
  useEffect(() => {
    const onDown = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) onClose(); };
    window.addEventListener("mousedown", onDown, true);
    return () => window.removeEventListener("mousedown", onDown, true);
  }, [onClose]);
  return (
    <div ref={ref} className="ui-popover lb-menu" style={{ left: xy.left, top: xy.top }}
      onPointerDown={(e) => e.stopPropagation()} onContextMenu={(e) => e.preventDefault()}>
      <Menu items={items} onClose={onClose} />
    </div>
  );
}
