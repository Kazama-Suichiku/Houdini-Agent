// 助手正文 Markdown 渲染：GFM 表格/任务列表 + KaTeX 公式 + 高亮代码卡 + 节点路径链接。
import { memo, type ReactNode } from "react";
import ReactMarkdown, { defaultUrlTransform, type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";
import { CodeBlock } from "./CodeBlock";
import { NODE_PATH_SCAN, PANEL_LINK_RE, isNodePath, openLink, focusNode, nodeTitle, useNodeHip } from "./links";
import "./markdown.css";

type MdNode = { type: string; value?: string; url?: string; children?: MdNode[] };

/** remark 插件：把普通文本里的 /obj/geo1/xx 变成链接节点（代码、已有链接内不处理） */
function remarkNodeLinks() {
  const walk = (node: MdNode) => {
    if (!node.children) return;
    if (node.type === "link" || node.type === "linkReference") return;
    const out: MdNode[] = [];
    let changed = false;
    for (const ch of node.children) {
      if (ch.type === "text" && ch.value && ch.value.includes("/")) {
        const s = ch.value;
        let last = 0;
        NODE_PATH_SCAN.lastIndex = 0;
        let m: RegExpExecArray | null;
        const parts: MdNode[] = [];
        while ((m = NODE_PATH_SCAN.exec(s))) {
          if (m.index > last) parts.push({ type: "text", value: s.slice(last, m.index) });
          parts.push({ type: "link", url: m[0], children: [{ type: "text", value: m[0] }] });
          last = m.index + m[0].length;
        }
        if (parts.length) {
          if (last < s.length) parts.push({ type: "text", value: s.slice(last) });
          out.push(...parts);
          changed = true;
          continue;
        }
      }
      walk(ch);
      out.push(ch);
    }
    if (changed) node.children = out;
  };
  return (tree: MdNode) => walk(tree);
}

function textOf(n: ReactNode): string {
  if (n == null || typeof n === "boolean") return "";
  if (typeof n === "string" || typeof n === "number") return String(n);
  if (Array.isArray(n)) return n.map(textOf).join("");
  if (typeof n === "object" && "props" in (n as any)) return textOf((n as any).props.children);
  return "";
}

function MdLink({ href, children }: { href?: string; children?: ReactNode }) {
  const hip = useNodeHip();
  const h = href || "";
  const node = isNodePath(h);
  const panel = PANEL_LINK_RE.test(h);
  return (
    <a href={h} className={node ? "md-node-link" : panel ? "md-link md-panel-link" : "md-link"}
      title={node ? nodeTitle(hip) : panel ? "打开场景面板" : h}
      onClick={(e) => {
        e.preventDefault();
        openLink(h, hip);
      }}>
      {children}
    </a>
  );
}

function MdNodeCode({ text, children }: { text: string; children?: ReactNode }) {
  const hip = useNodeHip();
  return (
    <code className="md-node-code" role="link" tabIndex={0} title={nodeTitle(hip)}
      onClick={() => focusNode(text, hip)} onKeyDown={(e) => e.key === "Enter" && focusNode(text, hip)}>
      {children}
    </code>
  );
}

const components: Components = {
  a({ href, children }) {
    return <MdLink href={href}>{children}</MdLink>;
  },
  pre({ children }) {
    // 围栏代码：children 是 <code className="language-xx">
    const child: any = Array.isArray(children) ? children[0] : children;
    const cls: string = child?.props?.className || "";
    const lang = /language-([\w+#.-]+)/.exec(cls)?.[1] || "";
    const code = textOf(child?.props?.children).replace(/\n$/, "");
    return <CodeBlock code={code} lang={lang} />;
  },
  code({ className, children }) {
    const text = textOf(children);
    if (!className && isNodePath(text)) return <MdNodeCode text={text}>{children}</MdNodeCode>;
    return <code className={className}>{children}</code>;
  },
  table({ children }) {
    return <div className="md-table-wrap"><table>{children}</table></div>;
  },
  img({ src, alt }) {
    return <img src={String(src || "")} alt={alt || ""} loading="lazy" decoding="async" />;
  },
  input({ type, checked }) {
    if (type === "checkbox") return <input type="checkbox" checked={!!checked} readOnly tabIndex={-1} />;
    return null;
  },
};

const remarkPlugins = [remarkGfm, remarkMath, remarkNodeLinks] as any[];
const rehypePlugins = [[rehypeKatex, { throwOnError: false, strict: false }]] as any[];
/** 默认会把非 http 协议的链接清空；保留面板直达链接 */
const urlTransform = (u: string) => (PANEL_LINK_RE.test(u) ? u : defaultUrlTransform(u));

/** 正文（衬线体）或紧凑（UI 字体，思考 / 卡片内）两种排版 */
export const Markdown = memo(function Markdown({ text, variant = "prose", className }: {
  text: string; variant?: "prose" | "compact"; className?: string;
}) {
  return (
    <div className={`md md-${variant}${className ? " " + className : ""}`}>
      <ReactMarkdown remarkPlugins={remarkPlugins} rehypePlugins={rehypePlugins} components={components} urlTransform={urlTransform}>
        {text}
      </ReactMarkdown>
    </div>
  );
});
