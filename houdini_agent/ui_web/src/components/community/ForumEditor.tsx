// 「社区」面板的 Markdown 编辑框：图片上传（选文件 / 粘贴截图）、附件上传（发帖时）、@ 找人补全。
// 图片上传后在光标处插入 ![名字](/api/community/media/<id>)；附件由父组件放进 attachments。
import { useEffect, useRef, useState } from "react";
import { ExternalLink, ImagePlus, Paperclip } from "lucide-react";
import { Button, Spinner, cx } from "../ui";
import { t, useLang } from "../../hooks";
import { rpc } from "../dialogs/rpc";
import { CommunityAvatar } from "./account";
import { asUser, forum, forumPasteImage, ForumError, type Author, type Media } from "./forumApi";

/** 上传 / 下载出错时的说明；额度不够时附「升级 / 加购」按钮 */
export function ForumErr({ err }: { err: ForumError | string | null }) {
  const L = useLang();
  if (!err) return null;
  const msg = typeof err === "string" ? err : err.message;
  const quota = typeof err !== "string" && err.code.startsWith("quota_");
  return (
    <div className="fm-err" role="alert">
      <span>{msg}</span>
      {quota && (
        <Button size="sm" variant="secondary" onClick={() => rpc("communityOpenBuy").catch(() => undefined)}>
          <ExternalLink size={13} />{t(L, "升级 / 加购", "Upgrade / buy more")}
        </Button>
      )}
    </div>
  );
}

const asErr = (e: unknown) => (e instanceof ForumError ? e : new ForumError(String((e as any)?.message || e)));

export function ForumEditor({ value, onChange, placeholder, threadId, maxLength, rows = 6, site, onAttach, autoFocus,
  onSubmit, disabled }: {
  value: string; onChange: (v: string) => void; placeholder?: string; threadId?: number; maxLength: number; rows?: number;
  site: string; onAttach?: (m: Media) => void; autoFocus?: boolean; onSubmit?: () => void; disabled?: boolean;
}) {
  const L = useLang();
  const ref = useRef<HTMLTextAreaElement>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState<ForumError | null>(null);
  const [mention, setMention] = useState<{ q: string; start: number } | null>(null);
  const [people, setPeople] = useState<Author[]>([]);
  const [pick, setPick] = useState(0);
  const valueRef = useRef(value);
  valueRef.current = value;

  const insert = (text: string) => {
    const el = ref.current;
    const v = valueRef.current;
    const a = el ? el.selectionStart : v.length;
    const b = el ? el.selectionEnd : v.length;
    const pre = v.slice(0, a);
    const lead = pre && !pre.endsWith("\n") ? "\n" : "";
    const next = pre + lead + text + "\n" + v.slice(b);
    onChange(next);
    requestAnimationFrame(() => {
      if (!el) return;
      const pos = (pre + lead + text + "\n").length;
      el.focus();
      el.setSelectionRange(pos, pos);
    });
  };

  const upload = async (kind: "image" | "file", run: () => Promise<{ media: Media }>) => {
    setErr(null);
    setBusy(kind);
    try {
      const d = await run();
      const m = d.media;
      if (kind === "image") insert(`![${m.name.replace(/\.[^.]+$/, "").replace(/[[\]]/g, "")}](/api/community/media/${m.id})`);
      else onAttach?.(m);
    } catch (e) {
      setErr(asErr(e));
    } finally {
      setBusy("");
    }
  };
  const pickAndUpload = async (kind: "image" | "file") => {
    const path = await rpc<string>("pickFile",
      kind === "image" ? t(L, "选择图片", "Choose an image") : t(L, "选择附件", "Choose an attachment"),
      kind === "image" ? "Images (*.png *.jpg *.jpeg *.gif *.webp)" : "", false).catch(() => "");
    if (path) upload(kind, () => forum("upload", { path, kind }));
  };

  // @ 补全：光标前是 @词 时按昵称前缀找人（停顿 250ms）
  const scan = () => {
    const el = ref.current;
    if (!el) return;
    const pre = el.value.slice(0, el.selectionStart);
    const m = /(^|[\s(（，。,.!?！？:：])@([^\s@]{1,32})$/.exec(pre);
    setMention(m ? { q: m[2], start: el.selectionStart - m[2].length - 1 } : null);
  };
  useEffect(() => {
    if (!mention) {
      setPeople([]);
      return;
    }
    const h = window.setTimeout(() => {
      forum<{ items: Author[] }>("users", { q: mention.q, thread: threadId || 0 })
        .then((d) => { setPeople(d.items || []); setPick(0); }, () => setPeople([]));
    }, 250);
    return () => window.clearTimeout(h);
  }, [mention?.q, threadId]);
  const choose = (a: Author) => {
    if (!mention) return;
    const el = ref.current;
    const v = valueRef.current;
    const end = el ? el.selectionStart : v.length;
    const ins = `@${a.name} `;
    onChange(v.slice(0, mention.start) + ins + v.slice(end));
    setMention(null);
    requestAnimationFrame(() => {
      if (!el) return;
      const pos = mention.start + ins.length;
      el.focus();
      el.setSelectionRange(pos, pos);
    });
  };
  const open = !!mention && people.length > 0;

  return (
    <div className="fm-editor">
      <div className="fm-editor-box">
        <textarea ref={ref} className="kit-textarea fm-textarea" value={value} rows={rows} maxLength={maxLength}
          placeholder={placeholder} autoFocus={autoFocus} disabled={disabled} spellCheck={false}
          onChange={(e) => { onChange(e.target.value); requestAnimationFrame(scan); }}
          onClick={scan}
          onBlur={() => window.setTimeout(() => setMention(null), 150)}
          onPaste={(e) => {
            if (Array.from(e.clipboardData?.items || []).some((i) => i.type.startsWith("image/"))) {
              e.preventDefault();
              upload("image", forumPasteImage);
            }
          }}
          onKeyDown={(e) => {
            if (open) {
              if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                e.preventDefault();
                setPick((p) => (p + (e.key === "ArrowDown" ? 1 : people.length - 1)) % people.length);
                return;
              }
              if ((e.key === "Enter" || e.key === "Tab") && !e.nativeEvent.isComposing) {
                e.preventDefault();
                choose(people[pick]);
                return;
              }
              if (e.key === "Escape") {
                e.preventDefault();
                setMention(null);
                return;
              }
            }
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && onSubmit) {
              e.preventDefault();
              onSubmit();
            }
          }} />
        {open && (
          <div className="fm-mention-list" role="listbox">
            {people.map((p, i) => (
              <button key={String(p.id)} role="option" aria-selected={i === pick} className={cx("fm-mention-item", i === pick && "is-on")}
                onMouseDown={(e) => { e.preventDefault(); choose(p); }}>
                <CommunityAvatar user={asUser(site, p)} className="fm-avatar is-xs" />
                <span>{p.name}</span>
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="fm-editor-bar">
        <Button size="sm" variant="ghost" disabled={!!busy || disabled} onClick={() => pickAndUpload("image")}
          title={t(L, "也可以直接粘贴截图", "You can also paste a screenshot")}>
          {busy === "image" ? <Spinner size={12} /> : <ImagePlus size={13} />}{t(L, "图片", "Image")}
        </Button>
        {onAttach && (
          <Button size="sm" variant="ghost" disabled={!!busy || disabled} onClick={() => pickAndUpload("file")}>
            {busy === "file" ? <Spinner size={12} /> : <Paperclip size={13} />}{t(L, "附件", "Attachment")}
          </Button>
        )}
        <span className="fm-faint fm-editor-hint">
          {t(L, "Markdown · @ 提到某人 · 粘贴截图即上传", "Markdown · @ to mention · paste a screenshot to upload")}
        </span>
        <span className="fm-faint">{value.length} / {maxLength}</span>
      </div>
      <ForumErr err={err} />
    </div>
  );
}
