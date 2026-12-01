import { memo, useEffect, useRef, useState } from "react";
import { Check, Copy, PanelRight, Plus } from "lucide-react";
import { call } from "../../bridge";
import { t, useLang } from "../../hooks";
import { Tooltip } from "../ui";
import { highlight, normLang } from "./highlight";
import { copyText } from "./links";

const LABEL: Record<string, string> = { vex: "VEX", python: "Python", json: "JSON", bash: "Shell", powershell: "PowerShell", c: "C" };

/** 代码卡：顶栏（语言 + 复制 + Artifact / 新建 Wrangle）+ 高亮正文（横向滚动，不折行） */
export const CodeBlock = memo(function CodeBlock({ code, lang, streaming, actions = true }: {
  code: string; lang?: string; streaming?: boolean; actions?: boolean;
}) {
  const L = useLang();
  const n = normLang(lang);
  const rawLang = (lang || "").trim();
  const label = LABEL[n] || (rawLang && rawLang !== "code" ? rawLang : "code");
  const [copied, setCopied] = useState(false);
  const timer = useRef(0);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const isVex = n === "vex";
  const canArtifact = actions && (isVex || n === "python" || n === "c");

  const onCopy = async () => {
    if (await copyText(code, false)) {
      setCopied(true);
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setCopied(false), 1400);
    }
  };

  return (
    <div className={"md-code" + (streaming ? " is-streaming" : "")}>
      <div className="md-code-head">
        <span className="md-code-lang">{label}</span>
        {streaming && <span className="md-code-live shimmer-text">{t(L, "正在写入…", "Writing…")}</span>}
        <span className="md-code-actions">
          {canArtifact && (
            <Tooltip label={t(L, "在 Artifact 面板中打开（可编辑并写入节点）", "Open in Artifact panel")}>
              <button className="md-code-btn"
                onClick={() => call("openArtifact", `${rawLang || "code"} snippet`, rawLang || n, code).catch(() => undefined)}>
                <PanelRight size={13} /><span>Artifact</span>
              </button>
            </Tooltip>
          )}
          {actions && isVex && (
            <Tooltip label={t(L, "用这段 VEX 新建 Attribute Wrangle 节点", "Create an Attribute Wrangle from this VEX")}>
              <button className="md-code-btn" onClick={() => call("createWrangle", code).catch(() => undefined)}>
                <Plus size={13} /><span>Wrangle</span>
              </button>
            </Tooltip>
          )}
          <Tooltip label={t(L, "复制代码", "Copy code")}>
            <button className="md-code-btn" onClick={onCopy} aria-label={t(L, "复制代码", "Copy code")}>
              {copied ? <Check size={13} /> : <Copy size={13} />}
              <span>{copied ? t(L, "已复制", "Copied") : t(L, "复制", "Copy")}</span>
            </button>
          </Tooltip>
        </span>
      </div>
      <pre className="md-code-body"><code className={`hljs language-${n}`} dangerouslySetInnerHTML={{ __html: highlight(code, lang) }} /></pre>
    </div>
  );
});
