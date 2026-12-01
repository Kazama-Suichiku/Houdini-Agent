// Meshy 云资产库：账号条 + 资产网格（导入到 Houdini / 打开网页）+ 加载更多。对应 QML LibraryContent。
// 数据：libraryItems() / meshyAccount()；libraryChanged、meshyAccountChanged 时刷新；libraryLoading 属性。
import { useState } from "react";
import { Box, ExternalLink, Image as ImageIcon, LogOut, Plus, RefreshCw, Search } from "lucide-react";
import { Button, IconButton, Spinner, cx } from "../ui";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { Badge, Empty } from "../dialogs/kit";
import { rpc, useRpc } from "../dialogs/rpc";
import "./library.css";

interface Asset {
  id: string; kind?: string; prompt?: string; thumbnail?: string; created_label?: string; credits?: number | string;
  importable?: boolean; expired?: boolean; cached?: boolean; importing?: boolean; import_stage?: string;
}
interface Acct { connected: boolean; key: string; balance: number }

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
  const { data: acct } = useRpc<Acct>("meshyAccount", [], { connected: false, key: "", balance: -1 }, { signals: ["meshyAccountChanged"] });
  const [q, setQ] = useState("");
  const kindLabel = (k?: string) => ({
    "image-to-3d": t(lang, "图生3D", "Image→3D"), "text-to-3d": t(lang, "文生3D", "Text→3D"),
    retexture: t(lang, "重打材质", "Retexture"), remesh: t(lang, "重拓扑", "Remesh"),
  } as Record<string, string>)[k || ""] || k || "";
  const generate = () => {
    rpc("composePrefill", t(lang, "用 Meshy 生成一个 ", "Use Meshy to generate a ")).catch(() => {});
    rpc("setLibraryOpen", false).catch(() => {});
  };
  const shown = q.trim() ? items.filter((x) => (x.prompt || "").toLowerCase().includes(q.trim().toLowerCase())) : items;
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
          <input value={q} placeholder={t(lang, "搜索提示词", "Search prompts")} onChange={(e) => setQ(e.target.value)} />
        </div>
        <IconButton size="sm" icon={loading ? <Spinner size={12} /> : <RefreshCw />} label={t(lang, "刷新", "Refresh")}
          disabled={!!loading || !acct.connected} onClick={() => rpc("refreshLibrary")} />
        <IconButton size="sm" icon={<ExternalLink />} label={t(lang, "Meshy 工作台", "Meshy workspace")} onClick={() => rpc("openMeshy", "workspace")} />
        <Button size="sm" variant="secondary" onClick={generate}><Plus size={13} />{t(lang, "生成", "Generate")}</Button>
      </div>

      <div className="lib-scroll">
        {shown.length === 0 ? (
          loading ? <div className="lib-loading"><Spinner /><span>{t(lang, "加载中…", "Loading…")}</span></div> : (
            <Empty icon={<Box />} title={acct.connected ? (q ? t(lang, "没有匹配的资产", "No matching assets") : t(lang, "暂无资产", "No assets yet")) : t(lang, "登录 Meshy 同步你的资产", "Sign in to Meshy to sync assets")}
              desc={acct.connected ? t(lang, "在对话里让助手用 Meshy 生成，完成后会出现在这里。", "Ask the assistant to generate with Meshy; results appear here.") : undefined}>
              {acct.connected ? (
                <>
                  <Button size="sm" variant="primary" onClick={generate}><Plus size={13} />{t(lang, "用 Meshy 生成", "Generate with Meshy")}</Button>
                  <Button size="sm" variant="ghost" onClick={() => rpc("openMeshy", "workspace")}>{t(lang, "去 Meshy 工作台", "Open Meshy workspace")}</Button>
                </>
              ) : (
                <Button size="sm" variant="primary" onClick={() => rpc("openMeshyLogin")}>{t(lang, "登录 / 配置 Key", "Sign in / add key")}</Button>
              )}
            </Empty>
          )
        ) : (
          <>
            <div className="lib-grid">
              {shown.map((a) => <AssetCard key={a.id} a={a} kindLabel={kindLabel} />)}
            </div>
            {!q && (
              <div className="lib-more">
                <Button size="sm" variant="ghost" disabled={!!loading} onClick={() => rpc("loadMoreLibrary")}>
                  {loading && <Spinner size={12} />}{t(lang, "加载更多", "Load more")}
                </Button>
              </div>
            )}
          </>
        )}
      </div>

      <div className="lib-foot">
        <button className="kit-link" onClick={() => rpc("openMeshy", "workspace")}>{t(lang, "在 Meshy 网页管理全部资产", "Manage all assets on Meshy")}<ExternalLink /></button>
        <button className="kit-link" onClick={() => rpc("openMeshy", "pricing")}>{t(lang, "Meshy 定价", "Pricing")}</button>
      </div>
    </div>
  );
}

function AssetCard({ a, kindLabel }: { a: Asset; kindLabel: (k?: string) => string }) {
  const lang = useLang();
  const [broken, setBroken] = useState(false);
  const meta = [a.created_label, a.credits !== undefined && a.credits !== null && a.credits !== "" ? `${a.credits} cr` : ""].filter(Boolean).join(" · ");
  return (
    <div className={cx("lib-card", a.importing && "is-importing")}>
      <div className="lib-thumb">
        {a.thumbnail && !broken ? <img src={imgSrc(a.thumbnail)} alt="" loading="lazy" onError={() => setBroken(true)} />
          : <span className="lib-thumb-ph"><ImageIcon size={20} /></span>}
        {a.kind && <span className="lib-kind">{kindLabel(a.kind)}</span>}
        {(a.cached || a.expired) && (
          <span className="lib-status"><Badge tone={a.cached ? "ok" : "warn"}>{a.cached ? t(lang, "已缓存", "Cached") : t(lang, "已过期", "Expired")}</Badge></span>
        )}
        {a.importing && (
          <div className="lib-overlay"><Spinner size={16} /><span>{a.import_stage || t(lang, "导入中…", "Importing…")}</span></div>
        )}
      </div>
      <div className="lib-body">
        <div className="lib-prompt" title={a.prompt || ""}>{a.prompt || "—"}</div>
        <div className="lib-meta">{meta}</div>
        <div className="lib-actions">
          {a.importing ? <span className="lib-stage">{a.import_stage || t(lang, "导入中…", "Importing…")}</span>
            : a.importable ? (
              <Button size="sm" variant="secondary" onClick={() => rpc("importLibraryItem", a.id)}>{t(lang, "导入到 Houdini", "Import")}</Button>
            ) : <span className="lib-stage">{t(lang, "已过期", "Expired")}</span>}
        </div>
      </div>
    </div>
  );
}
