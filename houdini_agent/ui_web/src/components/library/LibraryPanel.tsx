// Meshy 资产库：账号条 + 筛选 / 搜索 + 资产网格。
// 数据来自本地索引（后台每 30 分钟同步一次元数据和图片，模型用到时才下载）：libraryItems() / libraryStatus() / meshyAccount()。
// 每个资产：导入 Houdini、导出到任意目录（GLB / FBX / OBJ / USDZ，图片资产导出图片）、交给 Agent 继续用、打开本地文件夹。
import { useMemo, useState } from "react";
import { Box, Clock, Download, ExternalLink, FolderOpen, Image as ImageIcon, LogOut, MessageSquarePlus, MoreHorizontal, Plus, RefreshCw, Search } from "lucide-react";
import { Button, IconButton, MenuButton, Spinner, cx } from "../ui";
import type { MenuItem } from "../ui";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { Badge, Empty, Segmented } from "../dialogs/kit";
import { rpc, useRpc } from "../dialogs/rpc";
import "./library.css";

interface Asset {
  id: string; kind: string; prompt: string; isImage: boolean; thumbnail: string; images: string[];
  created: number; expires: number; credits?: number | null; formats: string[]; local: boolean; expired: boolean; job: string;
}
interface Acct { connected: boolean; key: string; balance: number }
interface LibStatus { count: number; synced_at: number; last_error: string; syncing: boolean }
type Filter = "all" | "3d" | "image" | "local";

const PAGE = 60;
const HOUR = 3600;

export function imgSrc(s?: string) {
  if (!s) return "";
  const v = String(s);
  if (/^(https?:|data:|file:)/.test(v)) return v;
  return "file:///" + v.replace(/\\/g, "/").replace(/^\/+/, "");
}

export function LibraryPanel() {
  const lang = useLang();
  const loading = useCtl<boolean>("libraryLoading");
  const { data: items } = useRpc<Asset[]>("libraryItems", [], [], { signals: ["libraryChanged"] });
  const { data: st } = useRpc<LibStatus>("libraryStatus", [], { count: 0, synced_at: 0, last_error: "", syncing: false },
    { signals: ["libraryChanged", "libraryLoadingChanged"] });
  const { data: acct } = useRpc<Acct>("meshyAccount", [], { connected: false, key: "", balance: -1 }, { signals: ["meshyAccountChanged"] });
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [shown, setShown] = useState(PAGE);

  const list = useMemo(() => {
    const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return items.filter((a) => {
      if (filter === "3d" && a.isImage) return false;
      if (filter === "image" && !a.isImage) return false;
      if (filter === "local" && !a.local) return false;
      const hay = `${a.prompt} ${a.id}`.toLowerCase();
      return words.every((w) => hay.includes(w));
    });
  }, [items, q, filter]);
  const counts = useMemo(() => ({
    all: items.length, "3d": items.filter((a) => !a.isImage).length,
    image: items.filter((a) => a.isImage).length, local: items.filter((a) => a.local).length,
  }), [items]);

  const generate = () => {
    rpc("composePrefill", t(lang, "用 Meshy 生成一个 ", "Use Meshy to generate a ")).catch(() => {});
    rpc("setLibraryOpen", false).catch(() => {});
  };
  const low = acct.connected && acct.balance >= 0 && acct.balance < 20;

  return (
    <div className="lib">
      <div className="lib-acct">
        <span className={cx("lib-led", acct.connected && "is-on")} />
        <div className="lib-acct-main">
          <div className="lib-acct-title">
            {acct.connected ? t(lang, "Meshy 已连接", "Meshy connected") : t(lang, "未连接 Meshy", "Meshy not connected")}
            {acct.connected && acct.key && <span className="kit-mono kit-muted"> · {acct.key}</span>}
          </div>
          <div className="lib-acct-sub">
            {acct.connected
              ? (acct.balance >= 0 ? <>{t(lang, "余额", "Balance")} <b className={cx(low && "is-low")}>{acct.balance}</b> credits</> : t(lang, "加载中…", "Loading…"))
              : t(lang, "登录 Meshy 同步你的资产与额度", "Sign in to sync your assets and credits")}
          </div>
        </div>
        {acct.connected ? (
          <>
            <Button size="sm" variant={low ? "primary" : "ghost"} onClick={() => rpc("openMeshy", "pricing")}>{t(lang, "充值", "Top up")}</Button>
            <IconButton size="sm" icon={<LogOut />} label={t(lang, "退出 Meshy", "Sign out of Meshy")} onClick={() => rpc("meshyLogout")} />
          </>
        ) : (
          <Button size="sm" variant="primary" onClick={() => rpc("openMeshyLogin")}>{t(lang, "登录 / 配置 Key", "Sign in / add key")}</Button>
        )}
      </div>

      <div className="lib-tools">
        <div className="lib-search"><Search size={13} />
          <input value={q} placeholder={t(lang, "搜索提示词或 id", "Search prompts or id")} onChange={(e) => { setQ(e.target.value); setShown(PAGE); }} />
        </div>
        <IconButton size="sm" icon={<Plus />} label={t(lang, "用 Meshy 生成", "Generate with Meshy")} onClick={generate} />
        <IconButton size="sm" icon={<ExternalLink />} label={t(lang, "Meshy 工作台", "Meshy workspace")} onClick={() => rpc("openMeshy", "workspace")} />
      </div>
      <div className="lib-filters">
        <Segmented<Filter> size="sm" value={filter} onChange={(k) => { setFilter(k); setShown(PAGE); }} options={[
          { key: "all", label: <>{t(lang, "全部", "All")}<i>{counts.all}</i></> },
          { key: "3d", label: <>3D<i>{counts["3d"]}</i></> },
          { key: "image", label: <>{t(lang, "图片", "Images")}<i>{counts.image}</i></> },
          { key: "local", label: <>{t(lang, "已下载", "Downloaded")}<i>{counts.local}</i></> },
        ]} />
      </div>
      <div className="lib-sync">
        <span>{loading ? t(lang, "正在同步…", "Syncing…") : st.synced_at ? t(lang, `${ago(st.synced_at, lang)}同步`, `Synced ${ago(st.synced_at, lang)}`) : t(lang, "尚未同步", "Not synced yet")}
          {st.last_error && !loading && <span className="lib-sync-err" title={st.last_error}> · {t(lang, "部分失败", "partly failed")}</span>}
        </span>
        <span className="lib-sync-note">{t(lang, "云端文件保留 3 天，模型用到时才下载", "Cloud files last 3 days; models download on use")}</span>
        <IconButton size="sm" icon={loading ? <Spinner size={12} /> : <RefreshCw />} label={t(lang, "立即同步", "Sync now")}
          disabled={!!loading || !acct.connected} onClick={() => rpc("refreshLibrary")} />
      </div>

      <div className="lib-scroll">
        {list.length === 0 ? (
          loading && !items.length ? <div className="lib-loading"><Spinner /><span>{t(lang, "同步中…", "Syncing…")}</span></div> : (
            <Empty icon={<Box />} title={acct.connected ? (q || filter !== "all" ? t(lang, "没有匹配的资产", "No matching assets") : t(lang, "暂无资产", "No assets yet")) : t(lang, "登录 Meshy 同步你的资产", "Sign in to Meshy to sync assets")}
              desc={acct.connected ? t(lang, "在对话里让 Agent 用 Meshy 生成，完成后会出现在这里。", "Ask the agent to generate with Meshy; results appear here.") : undefined}>
              {acct.connected ? (
                <Button size="sm" variant="primary" onClick={generate}><Plus size={13} />{t(lang, "用 Meshy 生成", "Generate with Meshy")}</Button>
              ) : (
                <Button size="sm" variant="primary" onClick={() => rpc("openMeshyLogin")}>{t(lang, "登录 / 配置 Key", "Sign in / add key")}</Button>
              )}
            </Empty>
          )
        ) : (
          <>
            <div className="lib-grid">
              {list.slice(0, shown).map((a) => <AssetCard key={a.id} a={a} />)}
            </div>
            {list.length > shown && (
              <div className="lib-more">
                <Button size="sm" variant="ghost" onClick={() => setShown((n) => n + PAGE)}>
                  {t(lang, `显示更多（还有 ${list.length - shown} 个）`, `Show more (${list.length - shown} left)`)}
                </Button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function AssetCard({ a }: { a: Asset }) {
  const lang = useLang();
  const [broken, setBroken] = useState(false);
  const kind = kindLabel(a.kind, lang);
  const left = a.expires ? a.expires - Date.now() / 1000 : Infinity;
  const usable = a.local || !a.expired;
  const meta = [date(a.created), a.credits !== undefined && a.credits !== null ? `${a.credits} cr` : ""].filter(Boolean).join(" · ");

  const exportItems: MenuItem[] = a.isImage
    ? [{ key: "img", label: t(lang, "导出图片到…", "Export images to…"), icon: <Download />, disabled: !a.images.length, onSelect: () => rpc("exportLibraryItem", a.id, "") }]
    : a.formats.map((f) => ({ key: f, label: t(lang, `导出 ${f.toUpperCase()} 到…`, `Export ${f.toUpperCase()} to…`), icon: <Download />,
        disabled: !usable, onSelect: () => rpc("exportLibraryItem", a.id, f) }));
  const menu: MenuItem[] = [
    { key: "chat", label: t(lang, "交给 Agent", "Use in chat"), icon: <MessageSquarePlus />, hint: t(lang, "导入别处 / 改材质 / 重新生成", "import elsewhere / retexture / regenerate"), onSelect: () => rpc("useLibraryItemInChat", a.id) },
    ...(exportItems.length ? [{ key: "sep1", label: "", separator: true } as MenuItem, ...exportItems] : []),
    { key: "sep2", label: "", separator: true },
    { key: "open", label: t(lang, "打开本地文件夹", "Open local folder"), icon: <FolderOpen />, disabled: !a.local && !a.thumbnail, onSelect: () => rpc("revealLibraryItem", a.id) },
  ];

  let badge: React.ReactNode = null;
  if (a.local) badge = <Badge tone="ok">{t(lang, "已下载", "Downloaded")}</Badge>;
  else if (a.expired) badge = <Badge>{t(lang, "云端已过期", "Expired")}</Badge>;
  else if (left < 24 * HOUR) badge = <Badge tone="warn"><Clock size={10} />{t(lang, `${Math.max(1, Math.round(left / HOUR))} 小时后过期`, `expires in ${Math.max(1, Math.round(left / HOUR))}h`)}</Badge>;

  return (
    <div className={cx("lib-card", a.job && "is-busy", !usable && "is-expired")}>
      <div className="lib-thumb">
        {a.thumbnail && !broken ? <img src={imgSrc(a.thumbnail)} alt="" loading="lazy" onError={() => setBroken(true)} />
          : <span className="lib-thumb-ph">{a.isImage ? <ImageIcon size={20} /> : <Box size={20} />}</span>}
        <span className="lib-kind">{kind}</span>
        {badge && <span className="lib-status">{badge}</span>}
        {a.job && <div className="lib-overlay"><Spinner size={16} /><span>{a.job}</span></div>}
      </div>
      <div className="lib-body">
        <div className="lib-prompt" title={a.prompt || a.id}>{a.prompt || <span className="kit-muted">{kind} · {a.id.slice(-6)}</span>}</div>
        <div className="lib-meta">{meta}</div>
        <div className="lib-actions">
          {a.isImage || !usable ? (
            <Button size="sm" variant="secondary" disabled={!!a.job} onClick={() => rpc("useLibraryItemInChat", a.id)}>
              <MessageSquarePlus size={13} />{usable ? t(lang, "交给 Agent", "Use in chat") : t(lang, "重新生成", "Regenerate")}
            </Button>
          ) : (
            <Button size="sm" variant="secondary" disabled={!!a.job} onClick={() => rpc("importLibraryItem", a.id)}>
              {t(lang, "导入 Houdini", "Import to Houdini")}
            </Button>
          )}
          <MenuButton placement="bottom-end" items={menu} trigger={({ onClick, ref }) => (
            <button ref={ref} className="lib-more-btn" aria-label={t(lang, "更多", "More")} onClick={onClick}><MoreHorizontal size={15} /></button>
          )} />
        </div>
      </div>
    </div>
  );
}

function kindLabel(k: string, lang: ReturnType<typeof useLang>) {
  return ({
    "text-to-3d": t(lang, "文生3D", "Text→3D"), "image-to-3d": t(lang, "图生3D", "Image→3D"), "multi-image-to-3d": t(lang, "多图生3D", "Multi-image→3D"),
    retexture: t(lang, "重打材质", "Retexture"), remesh: t(lang, "重拓扑", "Remesh"),
    "text-to-image": t(lang, "文生图", "Text→Image"), "image-to-image": t(lang, "图生图", "Image→Image"),
  } as Record<string, string>)[k] || k;
}

function date(ts: number) {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  return d.toDateString() === new Date().toDateString()
    ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString([], { year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric", month: "numeric", day: "numeric" });
}

function ago(ts: number, lang: ReturnType<typeof useLang>) {
  const s = Date.now() / 1000 - ts;
  if (s < 60) return t(lang, "刚刚", "just now");
  if (s < HOUR) return t(lang, `${Math.round(s / 60)} 分钟前`, `${Math.round(s / 60)} min ago`);
  if (s < 24 * HOUR) return t(lang, `${Math.round(s / HOUR)} 小时前`, `${Math.round(s / HOUR)} h ago`);
  return t(lang, `${Math.round(s / 86400)} 天前`, `${Math.round(s / 86400)} d ago`);
}
