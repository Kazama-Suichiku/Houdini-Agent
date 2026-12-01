import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { IconButton } from "../ui";
import { t, useLang } from "../../hooks";

type State = { srcs: string[]; index: number } | null;
let setter: ((s: State) => void) | null = null;

/** 打开图片大图预览（可左右切换） */
export function openLightbox(srcs: string[], index = 0) {
  if (srcs.length) setter?.({ srcs, index: Math.max(0, Math.min(index, srcs.length - 1)) });
}

export function LightboxHost() {
  const L = useLang();
  const [st, setSt] = useState<State>(null);
  useEffect(() => {
    setter = setSt;
    return () => {
      setter = null;
    };
  }, []);
  useEffect(() => {
    if (!st) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSt(null);
      else if (e.key === "ArrowLeft") setSt((s) => (s ? { ...s, index: Math.max(0, s.index - 1) } : s));
      else if (e.key === "ArrowRight") setSt((s) => (s ? { ...s, index: Math.min(s.srcs.length - 1, s.index + 1) } : s));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [st]);
  if (!st) return null;
  const many = st.srcs.length > 1;
  return createPortal(
    <div className="tr-lightbox" onMouseDown={(e) => e.target === e.currentTarget && setSt(null)}>
      <img src={st.srcs[st.index]} alt="" onMouseDown={(e) => e.stopPropagation()} />
      <div className="tr-lightbox-bar">
        {many && <IconButton icon={<ChevronLeft />} label={t(L, "上一张", "Previous")} disabled={st.index === 0}
          onClick={() => setSt({ ...st, index: st.index - 1 })} />}
        {many && <span className="tr-lightbox-count">{st.index + 1} / {st.srcs.length}</span>}
        {many && <IconButton icon={<ChevronRight />} label={t(L, "下一张", "Next")} disabled={st.index >= st.srcs.length - 1}
          onClick={() => setSt({ ...st, index: st.index + 1 })} />}
        <IconButton icon={<X />} label={t(L, "关闭", "Close")} shortcut="Esc" onClick={() => setSt(null)} />
      </div>
    </div>,
    document.body,
  );
}
