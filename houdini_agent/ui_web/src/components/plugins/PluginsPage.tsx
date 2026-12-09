// 插件目录（主区整页，Claude 桌面端「插件」页式）：首页分区 / 某分区全部 / 搜索结果 / 详情。
// 数据：pluginCatalog（已安装 + 精选目录，前端自己分区）；MCP Registry 长尾（未验证）量大，走 pluginRegistry 按需搜索 / 翻页。
// 安装走 stagePlugin → pluginStaged → 审核弹窗（InstallHost）。
import { useEffect, useMemo, useState } from "react";
import { Blocks, ChevronDown, FolderOpen, Github, ListFilter, PanelLeft, Plus, RefreshCw, Search, X } from "lucide-react";
import { useApp } from "../../store";
import { t, useLang } from "../../hooks";
import { Button, IconButton, MenuButton } from "../ui";
import { Empty, Field, Modal, Segmented, TextInput } from "../dialogs/kit";
import { rpc, useRpc } from "../dialogs/rpc";
import { useMainView, type PluginSection } from "./view";
import { BackLink, CardGrid, PLUGIN_SIGNALS, PluginCtx, RowList, SectionHead, stage, type Lang } from "./parts";
import { PluginDetailView } from "./PluginDetail";
import type { PluginCard, PluginCatalog, PluginKind } from "./types";
import "./plugins.css";

const EMPTY: PluginCatalog = { plugins: [], updated: "", error: "" };
const HOME_MAX = 6;

type KindFilter = "all" | Exclude<PluginKind, "hooks">;
interface Flags { installed: boolean; official: boolean; updates: boolean; verified: boolean }

function sectionTitle(lang: Lang, s: PluginSection) {
  switch (s) {
    case "installed": return t(lang, "您的插件", "Your plugins");
    case "official": return t(lang, "官方", "Official");
    case "featured": return t(lang, "推荐", "Featured");
    case "mcp": return t(lang, "连接器 · 已验证", "Connectors · verified");
    case "mcp_login": return t(lang, "连接器 · 登录即用", "Connectors · sign in to use");
    case "mcp_key": return t(lang, "连接器 · 需要你的 key 或软件", "Connectors · need your key or app");
    case "approval": return t(lang, "连接器 · 需要服务方审批", "Connectors · need provider approval");
    case "unverified": return t(lang, "未验证 · MCP Registry 收录", "Unverified · from the MCP Registry");
    case "skills": return t(lang, "Skills 工作流", "Skills workflows");
    case "latest": return t(lang, "最新添加", "Recently added");
  }
}

// 未验证的（MCP Registry 长尾）只出现在自己的分区和搜索结果里，不混进推荐 / 已验证 / 最新；
// 需要服务方审批的（登录不了）默认不展示，只在自己的分区里
const hidden = (p: PluginCard) => p.verify.status === "needs_approval" && !p.installed;

function sectionItems(all: PluginCard[], s: PluginSection): PluginCard[] {
  const fresh = all.filter((p) => !p.installed);
  const listed = fresh.filter((p) => p.verify.status !== "unverified" && !hidden(p));
  const vs = (p: PluginCard) => p.verify.status;
  switch (s) {
    case "installed": return all.filter((p) => p.installed);
    case "official": return listed.filter((p) => p.trust === "official");
    case "featured": return listed.filter((p) => p.featured);
    case "mcp": return listed.filter((p) => p.kinds.includes("mcp") && vs(p) === "connected");
    case "mcp_login": return listed.filter((p) => p.kinds.includes("mcp") && vs(p) === "needs_account");
    case "mcp_key": return listed.filter((p) => p.kinds.includes("mcp") && ["needs_key", "needs_app"].includes(vs(p)));
    case "approval": return fresh.filter(hidden);
    case "skills": return listed.filter((p) => p.kinds.includes("skills") && !p.kinds.includes("mcp"));
    case "latest": return [...listed].sort((a, b) => (b.added || "").localeCompare(a.added || ""));
    case "unverified": return [];       // 单独的 RegistrySection / RegistryPage
  }
}

const SECTIONS: PluginSection[] = ["installed", "official", "featured", "mcp", "mcp_login", "mcp_key", "skills", "latest"];

interface RegistryPage { items: PluginCard[]; more: boolean; error?: string }
const NO_REG: RegistryPage = { items: [], more: false };

/** MCP Registry 长尾（未验证，在线查）：输入停顿 400ms 后再搜 */
function useRegistry(query: string, limit: number, enabled: boolean) {
  const [q, setQ] = useState(query);
  useEffect(() => {
    const h = setTimeout(() => setQ(query), 400);
    return () => clearTimeout(h);
  }, [query]);
  return useRpc<RegistryPage>("pluginRegistry", [q, limit, 0], NO_REG, { signals: PLUGIN_SIGNALS, enabled });
}

export function PluginsPage({ sidebarOpen, onToggleSidebar }: { sidebarOpen: boolean; onToggleSidebar: () => void }) {
  const lang = useLang();
  const hasWindow = useApp((s) => !!s.win);
  const { detailId, section, openDetail, openSection } = useMainView();
  const { data: catalog, loading } = useRpc<PluginCatalog>("pluginCatalog", [], EMPTY, { signals: PLUGIN_SIGNALS });
  const [toRemove, setToRemove] = useState<PluginCard | null>(null);
  const ctx = useMemo(() => ({ askUninstall: setToRemove }), []);

  return (
    <PluginCtx.Provider value={ctx}>
      <div className="pg">
        <div className="pg-topbar">
          {!sidebarOpen && !hasWindow && (
            <IconButton icon={<PanelLeft />} label={t(lang, "展开侧栏", "Open sidebar")} shortcut="Ctrl+B" side="bottom"
              onClick={onToggleSidebar} />
          )}
        </div>
        <div className="pg-scroll">
          <div className="pg-wrap" key={detailId || section || "home"}>
            {detailId ? (
              <PluginDetailView id={detailId} catalog={catalog.plugins} onBack={() => openDetail(null)} onOpen={openDetail} />
            ) : section ? (
              <SectionPage section={section} all={catalog.plugins} onBack={() => openSection(null)} onOpen={openDetail} />
            ) : (
              <Home catalog={catalog} loading={loading} onOpen={openDetail} onSection={openSection} />
            )}
          </div>
        </div>
      </div>
      <UninstallConfirm p={toRemove} onClose={() => setToRemove(null)} />
    </PluginCtx.Provider>
  );
}

/* ---------------- 首页 ---------------- */

function Home({ catalog, loading, onOpen, onSection }: {
  catalog: PluginCatalog; loading: boolean; onOpen: (id: string) => void; onSection: (s: PluginSection, q?: string) => void;
}) {
  const lang = useLang();
  const [q, setQ] = useState("");
  const [kind, setKind] = useState<KindFilter>("all");
  const [flags, setFlags] = useState<Flags>({ installed: false, official: false, updates: false, verified: false });
  const [ghOpen, setGhOpen] = useState(false);

  const byKind = useMemo(
    () => (kind === "all" ? catalog.plugins : catalog.plugins.filter((p) => p.kinds.includes(kind))),
    [catalog.plugins, kind]);
  const ql = q.trim().toLowerCase();
  const anyFlag = flags.installed || flags.official || flags.updates || flags.verified;
  const flat = !!ql || anyFlag;
  const results = useMemo(() => byKind.filter((p) => !hidden(p) &&
    (!flags.installed || p.installed) && (!flags.official || p.trust === "official") && (!flags.updates || p.update_available) &&
    (!flags.verified || p.verify.status !== "unverified") &&
    (!ql || [p.name, p.description, p.publisher, p.id, ...p.categories].join(" ").toLowerCase().includes(ql))),
  [byKind, flags, ql]);

  // 只按关键词搜时才带上 Registry 长尾；勾了“已安装 / 官方 / 有更新 / 隐藏未验证”就不带
  const regOn = (kind === "all" || kind === "mcp") && !anyFlag;
  const { data: reg, loading: regLoading } = useRegistry(ql, 24, regOn && !!ql);
  const regItems = regOn && ql ? reg.items : [];
  const flag = (k: keyof Flags) => () => setFlags((f) => ({ ...f, [k]: !f[k] }));
  const pickFolder = async () => {
    const p = await rpc<string>("pickFolder", t(lang, "选择插件文件夹", "Choose a plugin folder"));
    if (p) stage("stagePlugin", p, p.split(/[\\/]/).filter(Boolean).pop() || p);
  };

  return (
    <>
      <h1 className="pg-title">{t(lang, "插件", "Plugins")}</h1>
      <div className="pg-toolbar">
        <label className="pg-search">
          <Search />
          <input value={q} placeholder={t(lang, "搜索插件", "Search plugins")} onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setQ("")} />
          {q && <button className="pg-search-clear" aria-label={t(lang, "清除", "Clear")} onClick={() => setQ("")}><X /></button>}
        </label>
        <Segmented<KindFilter> size="sm" value={kind} onChange={setKind} options={[
          { key: "all", label: t(lang, "全部", "All") },
          { key: "app", label: t(lang, "软件", "Apps") },
          { key: "mcp", label: t(lang, "连接器", "Connectors") },
          { key: "skills", label: "Skills" },
        ]} />
        <span className="pg-toolbar-gap" />
        <MenuButton placement="bottom-end" items={[
          { key: "i", label: t(lang, "只看已安装", "Installed only"), checked: flags.installed, onSelect: flag("installed") },
          { key: "o", label: t(lang, "只看官方", "Official only"), checked: flags.official, onSelect: flag("official") },
          { key: "u", label: t(lang, "有更新", "Has updates"), checked: flags.updates, onSelect: flag("updates") },
          { key: "v", label: t(lang, "隐藏未验证的", "Hide unverified"), checked: flags.verified, onSelect: flag("verified") },
        ]} trigger={({ onClick, ref, open }) => (
          <span ref={ref} className="pg-filter-btn">
            <IconButton icon={<ListFilter />} label={t(lang, "筛选", "Filter")} active={open || anyFlag} onClick={onClick} />
            {anyFlag && <span className="pg-filter-dot" />}
          </span>
        )} />
        <MenuButton placement="bottom-end" items={[
          { key: "gh", icon: <Github />, label: t(lang, "从 GitHub 添加…", "Add from GitHub…"), onSelect: () => setGhOpen(true) },
          { key: "dir", icon: <FolderOpen />, label: t(lang, "从本地文件夹添加…", "Add from a local folder…"), onSelect: pickFolder },
          { key: "sep", label: "", separator: true },
          { key: "ref", icon: <RefreshCw />, label: t(lang, "刷新目录", "Refresh catalog"), onSelect: () => rpc("refreshPluginCatalog") },
        ]} trigger={({ onClick, ref }) => (
          <span ref={ref}><Button variant="primary" size="sm" onClick={onClick}><Plus size={14} />{t(lang, "添加", "Add")}<ChevronDown size={13} /></Button></span>
        )} />
      </div>

      {catalog.error && (
        <div className="kit-note is-warn pg-note">{t(lang, "插件目录没有更新成功：", "Couldn't refresh the catalog: ")}{catalog.error}</div>
      )}

      {flat ? (
        <section className="pg-sec">
          <SectionHead title={t(lang, `${results.length + regItems.length}${reg.more && regItems.length ? "+" : ""} 个结果`,
            `${results.length + regItems.length}${reg.more && regItems.length ? "+" : ""} results`)}
            more={t(lang, "清除筛选", "Clear filters")}
            onMore={() => { setQ(""); setFlags({ installed: false, official: false, updates: false, verified: false }); }} />
          {results.length || regItems.length || regLoading ? <>
            {results.some((p) => p.verify.status !== "unverified") &&
              <CardGrid items={results.filter((p) => p.verify.status !== "unverified")} onOpen={onOpen} />}
            {(results.some((p) => p.verify.status === "unverified") || regItems.length > 0) && <>
              <SectionHead title={sectionTitle(lang, "unverified")}
                more={reg.more ? <>{t(lang, "显示更多", "Show more")} →</> : undefined}
                onMore={reg.more ? () => onSection("unverified", ql) : undefined} />
              <div className="kit-note pg-note">{t(lang, "这些服务器来自官方 MCP Registry，没有经过连接测试。只安装你信任的来源。",
                "These servers come from the official MCP Registry and haven't been connection-tested. Only install sources you trust.")}</div>
              <CardGrid items={[...results.filter((p) => p.verify.status === "unverified"), ...regItems]} onOpen={onOpen} />
            </>}
          </> : (
            <Empty icon={<Search />} title={t(lang, "没有匹配的插件", "No matching plugins")}
              desc={t(lang, "换个关键词，或从 GitHub / 本地文件夹添加。", "Try another keyword, or add one from GitHub or a local folder.")} />
          )}
        </section>
      ) : catalog.plugins.length === 0 ? (
        loading ? null : <Empty icon={<Blocks />} title={t(lang, "还没有插件", "No plugins yet")}
          desc={t(lang, "刷新目录，或从 GitHub / 本地文件夹添加。", "Refresh the catalog, or add one from GitHub or a local folder.")} />
      ) : SECTIONS.map((s) => {
        const items = sectionItems(byKind, s);
        if (!items.length) return null;
        const more = items.length > HOME_MAX;
        return (
          <section key={s} className="pg-sec">
            <SectionHead title={sectionTitle(lang, s)} more={<>{t(lang, "显示全部", "Show all")} →</>}
              onMore={more ? () => onSection(s) : undefined} />
            {s === "installed"
              ? <RowList items={items.slice(0, HOME_MAX)} onOpen={onOpen} />
              : <CardGrid items={items.slice(0, HOME_MAX)} onOpen={onOpen} />}
          </section>
        );
      })}
      {!flat && (() => {
        const n = sectionItems(byKind, "approval").length;
        return n > 0 && (
          <section className="pg-sec">
            <SectionHead title={sectionTitle(lang, "approval")} more={<>{t(lang, `查看 ${n} 个`, `View ${n}`)} →</>}
              onMore={() => onSection("approval")} />
            <div className="kit-note pg-note">{t(lang,
              "这些服务器在线，但服务方只接受预先审核过的应用，Houdini Agent 还没获得授权，暂时登录不了，所以默认不列出。",
              "These servers are up, but their providers only accept pre-approved apps. Houdini Agent isn't approved yet, so sign-in won't work and they're hidden by default.")}</div>
          </section>
        );
      })()}
      {!flat && regOn && (
        <section className="pg-sec">
          <SectionHead title={sectionTitle(lang, "unverified")}
            more={<>{t(lang, "搜索 Registry", "Search the Registry")} →</>} onMore={() => onSection("unverified")} />
          <div className="kit-note pg-note">{t(lang,
            "官方 MCP Registry 里还有几万个社区服务器，没有经过连接测试。上面搜索插件时会一起查；也可以点右边单独搜索。",
            "The official MCP Registry lists tens of thousands more community servers that haven't been connection-tested. Plugin search above includes them, or search them on their own.")}</div>
        </section>
      )}
      <GithubDialog open={ghOpen} onClose={() => setGhOpen(false)} />
    </>
  );
}

/* ---------------- 某分区全部 ---------------- */

function SectionPage({ section, all, onBack, onOpen }: {
  section: PluginSection; all: PluginCard[]; onBack: () => void; onOpen: (id: string) => void;
}) {
  const lang = useLang();
  const items = sectionItems(all, section);
  if (section === "unverified") return <RegistryPage onBack={onBack} onOpen={onOpen} />;
  return (
    <>
      <BackLink onClick={onBack} />
      <h1 className="pg-title">{sectionTitle(lang, section)}</h1>
      {section === "installed" ? <RowList items={items} onOpen={onOpen} /> : <CardGrid items={items} onOpen={onOpen} />}
    </>
  );
}


/* ---------------- MCP Registry 长尾（未验证）全部 ---------------- */

const PAGE = 60;

function RegistryPage({ onBack, onOpen }: { onBack: () => void; onOpen: (id: string) => void }) {
  const lang = useLang();
  const [q, setQ] = useState(() => useMainView.getState().query || "");
  const [limit, setLimit] = useState(PAGE);
  useEffect(() => setLimit(PAGE), [q]);
  const qq = q.trim().toLowerCase();
  const { data, loading } = useRegistry(qq, limit, !!qq);
  return (
    <>
      <BackLink onClick={onBack} />
      <h1 className="pg-title">{sectionTitle(lang, "unverified")}</h1>
      <div className="kit-note pg-note">{t(lang,
        "在线查询官方 MCP Registry（registry.modelcontextprotocol.io），只列能直接运行的（远程地址或 npm / PyPI 包），同一发布者最多显示几个。没有经过连接测试，安装前看清它要运行的命令，只安装你信任的来源。",
        "Searched live in the official MCP Registry (registry.modelcontextprotocol.io), listing only servers that run directly (a remote URL or an npm / PyPI package), a few per publisher. They haven't been connection-tested: check the commands before installing, and only install sources you trust.")}</div>
      {data.error && <div className="kit-note is-warn pg-note">{data.error}</div>}
      <div className="pg-toolbar">
        <label className="pg-search">
          <Search />
          <input value={q} autoFocus placeholder={t(lang, "搜索 MCP Registry（按名字）", "Search the MCP Registry (by name)")}
            onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Escape" && setQ("")} />
          {q && <button className="pg-search-clear" aria-label={t(lang, "清除", "Clear")} onClick={() => setQ("")}><X /></button>}
        </label>
      </div>
      {!qq ? <Empty icon={<Search />} title={t(lang, "输入关键词搜索", "Type to search")}
        desc={t(lang, "比如 blender、unity、render、notion。", "For example blender, unity, render, notion.")} />
        : data.items.length ? <CardGrid items={data.items} onOpen={onOpen} /> : !loading &&
        <Empty icon={<Search />} title={t(lang, "没有匹配的服务器", "No matching servers")} />}
      {qq && data.more && (
        <div className="pg-load-more">
          <Button size="sm" variant="secondary" disabled={loading} onClick={() => setLimit((n) => n + PAGE)}>
            {loading ? t(lang, "加载中…", "Loading…") : t(lang, "显示更多", "Show more")}
          </Button>
        </div>
      )}
    </>
  );
}

/* ---------------- 从 GitHub 添加 ---------------- */

const GH_RE = /^(https?:\/\/(www\.)?github\.com\/)?[\w.-]+\/[\w.-]+(\/[^\s@]*)?(@[\w./-]+)?\/?$/i;

function GithubDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const lang = useLang();
  const [v, setV] = useState("");
  const val = v.trim();
  const ok = GH_RE.test(val);
  const submit = () => {
    if (!ok) return;
    onClose();
    setV("");
    stage("stagePlugin", val, val.replace(/^https?:\/\/(www\.)?github\.com\//i, ""));
  };
  return (
    <Modal open={open} onClose={onClose} width={500} title={t(lang, "从 GitHub 添加插件", "Add a plugin from GitHub")}
      subtitle={t(lang, "安装前会先列出插件内容和它要运行的命令，由你确认。", "You'll review what the plugin contains and the commands it runs before it installs.")}
      footer={<>
        <Button size="sm" variant="secondary" onClick={onClose}>{t(lang, "取消", "Cancel")}</Button>
        <Button size="sm" variant="primary" disabled={!ok} onClick={submit}>{t(lang, "获取", "Fetch")}</Button>
      </>}>
      <Field label={t(lang, "仓库", "Repository")}
        hint={t(lang, "owner/repo，可带子目录和版本：owner/repo/plugins/x@v1.2，或直接粘贴 GitHub 链接。",
          "owner/repo, optionally with a subfolder and ref: owner/repo/plugins/x@v1.2, or paste a GitHub URL.")}>
        <TextInput mono autoFocus value={v} placeholder="owner/repo" onChange={(e) => setV(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && submit()} />
      </Field>
    </Modal>
  );
}

/* ---------------- 卸载确认 ---------------- */

function UninstallConfirm({ p, onClose }: { p: PluginCard | null; onClose: () => void }) {
  const lang = useLang();
  return (
    <Modal open={!!p} onClose={onClose} width={420} title={t(lang, `卸载「${p?.name || ""}」？`, `Uninstall “${p?.name || ""}”?`)}
      footer={<>
        <Button size="sm" variant="secondary" onClick={onClose}>{t(lang, "取消", "Cancel")}</Button>
        <Button size="sm" variant="danger" autoFocus onClick={() => {
          if (!p) return;
          rpc("uninstallPlugin", p.id);
          onClose();
        }}>{t(lang, "卸载", "Uninstall")}</Button>
      </>}>
      <p className="pg-confirm">
        {t(lang, "会删除这个插件的文件夹，它带来的 Skills、连接器和钩子都会移除。以后可以再从目录或原来源重新添加。",
          "This deletes the plugin's folder and removes its skills, connectors and hooks. You can add it again later from the catalog or its source.")}
      </p>
    </Modal>
  );
}
