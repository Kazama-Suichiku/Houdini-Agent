// mock 模式的帮助中心数据：直接读仓库里的 houdini_agent/help（与后端 help_docs.load 同样的结构）。
import topicsJson from "../../../help/topics.json";

const files = import.meta.glob("../../../help/*/*.md", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

export function mockHelpData(lang: string) {
  const L = lang === "en" ? "en" : "zh";
  const get = (id: string) => files[`../../../help/${L}/${id}.md`] ?? files[`../../../help/zh/${id}.md`];
  const topics = (topicsJson as any).topics.map((t: any) => ({
    id: t.id, icon: t.icon, title: t[L], desc: t["desc_" + L],
    articles: t.articles.map((id: string) => {
      const raw = get(id);
      if (!raw) return null;
      const lines = raw.replace(/\r\n/g, "\n").split("\n");
      const title = lines[0].startsWith("# ") ? lines[0].slice(2).trim() : id;
      const body = lines.slice(lines[0].startsWith("# ") ? 1 : 0).join("\n").replace(/^\n+/, "");
      const para = body.split("\n\n").map((p) => p.trim()).find((p) => p && !/^(#|\||-|1\.|```)/.test(p)) || "";
      return { id, title, summary: para.replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/[`*_>#|]+/g, "").replace(/\n/g, " "), body };
    }).filter(Boolean),
  })).filter((t: any) => t.articles.length);
  return JSON.stringify({ topics });
}
