// 产物面板：本会话所有代码块（VEX / Python …）的浏览、编辑、复制、存为模板、写入 Wrangle。
// 对应 QML ArtifactPanel。数据：artifactItems() / activeArtifact()；artifactsChanged、sessionsChanged 时刷新。
import { useEffect, useMemo, useRef, useState } from "react";
import hljs from "highlight.js/lib/core";
import cpp from "highlight.js/lib/languages/cpp";
import python from "highlight.js/lib/languages/python";
import glsl from "highlight.js/lib/languages/glsl";
import json from "highlight.js/lib/languages/json";
import bash from "highlight.js/lib/languages/bash";
import xml from "highlight.js/lib/languages/xml";
import { Bookmark, Check, ChevronDown, Code, Copy, Pencil, RotateCcw, Save, Send } from "lucide-react";
import { Button, IconButton, MenuButton, Tooltip, cx } from "../ui";
import { useSignal, t, useLang } from "../../hooks";
import { Badge, Empty } from "../dialogs/kit";
import { rpc, rpcSafe } from "../dialogs/rpc";

if (!hljs.getLanguage("cpp")) {
  hljs.registerLanguage("cpp", cpp);
  hljs.registerLanguage("python", python);
  hljs.registerLanguage("glsl", glsl);
  hljs.registerLanguage("json", json);
  hljs.registerLanguage("bash", bash);
  hljs.registerLanguage("xml", xml);
}
const LANG_MAP: Record<string, string> = { vex: "cpp", vfl: "cpp", hscript: "bash", py: "python", python: "python", c: "cpp", "c++": "cpp", glsl: "glsl", json: "json", sh: "bash", bash: "bash", xml: "xml", html: "xml" };

interface Art { id?: string; title: string; lang: string; code: string; row?: number }

function highlight(code: string, lang: string) {
  const l = LANG_MAP[lang.toLowerCase()] || (hljs.getLanguage(lang) ? lang : "");
  try {
    return l ? hljs.highlight(code, { language: l, ignoreIllegals: true }).value : hljs.highlightAuto(code).value;
  } catch {
    return code.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]!);
  }
}

export function ArtifactsTab() {
  const lang = useLang();
  const [items, setItems] = useState<Art[]>([]);
  const [cur, setCur] = useState<Art | null>(null);
  const [text, setText] = useState("");
  const [editing, setEditing] = useState(false);
  const [copied, setCopied] = useState(false);
  const curRef = useRef<Art | null>(null);
  curRef.current = cur;
  const dirty = !!cur && text !== cur.code;

  const reload = async (takeActive: boolean) => {
    const [list, act] = await Promise.all([
      rpcSafe<Art[]>([], "artifactItems"),
      rpcSafe<Art>({ title: "", lang: "vex", code: "" }, "activeArtifact"),
    ]);
    setItems(list);
    if (takeActive && act && act.code) {
      setCur(act);
      setText(act.code);
      setEditing(false);
    } else if (!curRef.current && list.length) {
      const last = list[list.length - 1];
      setCur(last);
      setText(last.code);
    }
  };
  useEffect(() => {
    reload(true);
  }, []);
  useSignal("artifactsChanged", () => reload(true));
  useSignal("sessionsChanged", () => {
    setCur(null);
    reload(true);
  });

  const html = useMemo(() => (cur ? highlight(text, cur.lang || "vex") : ""), [text, cur]);
  const lines = useMemo(() => text.split("\n").length, [text]);

  if (!cur || (!cur.code && !text)) {
    return (
      <Empty icon={<Code />} title={t(lang, "还没有产物", "No artifacts yet")}
        desc={t(lang, "点击任意代码块上的「Artifact」即可在此实时编辑、保存为模板或一键写入 Houdini Wrangle。",
          "Click “Artifact” on any code block to edit it here, save it as a template, or push it into a Houdini wrangle.")} />
    );
  }
  const pick = (a: Art) => {
    setCur(a);
    setText(a.code);
    setEditing(false);
  };
  const copy = () => {
    rpc("copyToClipboard", text).catch(() => navigator.clipboard?.writeText(text));
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1400);
  };
  const saveTemplate = () => {
    rpc("saveArtifactAsTemplate", cur.title || "Artifact", text, cur.lang || "vex").catch(() => {});
  };
  const commit = () => {
    rpc("openArtifact", cur.title, cur.lang, text).catch(() => {});
    setEditing(false);
  };

  return (
    <div className="art">
      <div className="art-bar">
        <MenuButton placement="bottom-start" items={() => items.map((a, i) => ({
          key: (a.id || "") + i,
          label: a.title || a.lang.toUpperCase(),
          hint: `${a.lang.toUpperCase()} · ${a.code.split("\n").length} ${t(lang, "行", "lines")}`,
          checked: a.code === cur.code && a.title === cur.title,
          onSelect: () => pick(a),
        }))} trigger={({ onClick, ref, open }) => (
          <button ref={ref} className={cx("art-title", open && "is-open")} onClick={onClick} disabled={items.length === 0}>
            <span className="art-title-text">{cur.title || t(lang, "产物", "Artifact")}</span>
            {items.length > 1 && <span className="art-count">{items.length}</span>}
            <ChevronDown size={14} />
          </button>
        )} />
        <Badge>{(cur.lang || "vex").toUpperCase()}</Badge>
        {dirty && <Badge tone="warn">{t(lang, "已修改", "Edited")}</Badge>}
        <span className="art-spacer" />
        <IconButton size="sm" icon={copied ? <Check /> : <Copy />} label={t(lang, "复制", "Copy")} onClick={copy} />
        <IconButton size="sm" icon={<Bookmark />} label={t(lang, "存为模板", "Save as template")} onClick={saveTemplate} />
        <IconButton size="sm" icon={<Pencil />} active={editing} label={editing ? t(lang, "预览", "Preview") : t(lang, "编辑", "Edit")}
          onClick={() => setEditing((e) => !e)} />
      </div>
      <div className="art-code">
        <div className="art-gutter" aria-hidden>
          {Array.from({ length: lines }, (_, i) => <span key={i}>{i + 1}</span>)}
        </div>
        {editing ? (
          <textarea className="art-edit" value={text} spellCheck={false} autoFocus
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Tab") {
                e.preventDefault();
                const el = e.currentTarget;
                const s = el.selectionStart;
                const v = text.slice(0, s) + "    " + text.slice(el.selectionEnd);
                setText(v);
                requestAnimationFrame(() => el.setSelectionRange(s + 4, s + 4));
              } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
                e.preventDefault();
                commit();
              }
            }} />
        ) : (
          <pre className="art-pre" onDoubleClick={() => setEditing(true)}><code className="hljs" dangerouslySetInnerHTML={{ __html: html + "\n" }} /></pre>
        )}
      </div>
      <div className="art-foot">
        {dirty && (
          <>
            <Tooltip label={t(lang, "撤销修改", "Revert changes")}>
              <Button size="sm" variant="ghost" onClick={() => setText(cur.code)}><RotateCcw size={13} />{t(lang, "还原", "Revert")}</Button>
            </Tooltip>
            <Tooltip label="Ctrl+S">
              <Button size="sm" variant="secondary" onClick={commit}><Save size={13} />{t(lang, "保存修改", "Save edits")}</Button>
            </Tooltip>
          </>
        )}
        <span className="art-spacer" />
        <Button size="sm" variant="primary" disabled={!text.trim()} onClick={() => rpc("createWrangle", text)}>
          <Send size={13} />{t(lang, "写入 Wrangle", "Push to wrangle")}
        </Button>
      </div>
    </div>
  );
}
