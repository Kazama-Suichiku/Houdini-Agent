// 聊天里的社区发布确认卡（block kind = community_publish，Python 侧 ui/mixins/community_mixin.py）。
// 显示标题 / 介绍 / 标签 / 文件 / 大小 / 页面预览 / 登录状态；用户点「发布」后才打包上传。
import { memo, useEffect, useState } from "react";
import { AlertCircle, Check, CloudUpload, ExternalLink, Eye, FileArchive, Square, Users, X } from "lucide-react";
import type { Block } from "../../types";
import { Button, Spinner, cx } from "../ui";
import { t, useLang } from "../../hooks";
import { rpc } from "../dialogs/rpc";
import { CommunityLogin, storageExtraText, useCommunityAccount } from "./account";
import "./community.css";

export function fmtSize(n: number): string {
  if (n >= 1024 * 1024 * 1024) return `${(n / 1024 / 1024 / 1024).toFixed(1)} GB`;
  if (n >= 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  if (n >= 1024) return `${Math.round(n / 1024)} KB`;
  return `${n} B`;
}

const APP_LABEL: Record<string, string> = { houdini: "Houdini", unreal: "Unreal Engine", other: "Other" };

export const CommunityPublishCard = memo(function CommunityPublishCard({ block }: { block: Block }) {
  const L = useLang();
  const acct = useCommunityAccount();
  const [showPreview, setShowPreview] = useState(true);
  const state = String(block.state || "pending");
  const isUpdate = block.mode === "update";
  const verb = isUpdate ? t(L, "更新", "Update") : t(L, "发布", "Publish");
  const files: { name: string; size: number }[] = block.files || [];
  const tags: string[] = block.tags || [];
  const prov = block.provenance || {};
  const loggedIn = acct.loggedIn;
  // 发布前按账号剩余作品空间检查（服务器同样会检查）；登录状态变化或卡片出现时刷新一次额度
  useEffect(() => {
    if (loggedIn && state === "pending") rpc("communityRefresh").catch(() => undefined);
  }, [loggedIn, state]);
  const quota = acct.user?.quota;
  const total = Number(block.total_bytes) || 0;
  const room = quota && !quota.unlimited ? quota.storage.limit - quota.storage.used : null;
  const noRoom = !isUpdate && !block.meta_only && room !== null && total > room;
  const cid = String(block.cid || "");
  const preview = String(block.preview || "");
  // iframe 不能直接加载 file://（sandbox 页面引用的本地图片会被拦），由 Python 换成本机预览服务器地址
  const [frameSrc, setFrameSrc] = useState("");
  useEffect(() => {
    if (!preview) return;
    let alive = true;
    rpc<string>("communityPreviewUrl", preview).then((u) => { if (alive) setFrameSrc(u || ""); }, () => undefined);
    return () => { alive = false; };
  }, [preview]);

  if (state === "cancelled" || state === "expired") {
    return (
      <div className="tr-resolved-line">
        {state === "cancelled" ? <X size={13} /> : <Square size={11} />}
        <span>{state === "cancelled" ? t(L, `已取消${verb}`, `${verb} cancelled`) : t(L, "发布卡已失效", "Publish card expired")}</span>
        <span className="tr-faint">· {block.title}</span>
      </div>
    );
  }

  const done = state === "done";
  const uploading = state === "uploading";

  return (
    <div className={cx("tr-card cm-card", done && "is-done")}>
      <div className="tr-card-head">
        <Users size={15} className="tr-accent" />
        <span className="tr-card-title">{isUpdate ? t(L, "更新社区作品", "Update community post") : t(L, "发布到社区", "Publish to the community")}</span>
        <span className="tr-card-sub">houdini-agent.com</span>
        <span className="tr-card-right">
          {done ? <span className="tr-op-state is-kept"><Check size={12} />{t(L, `已${verb}`, isUpdate ? "Updated" : "Published")}</span>
            : uploading ? <span className="tr-card-sub tr-mono">{Number(block.progress) || 0}%</span> : null}
        </span>
      </div>
      <div className="tr-card-body">
        <div className="cm-head">
          {block.cover ? <img className="cm-cover" src={block.cover} alt="" /> : null}
          <div className="cm-meta">
            <div className="cm-title">{block.title}</div>
            {block.summary && <div className="cm-summary">{block.summary}</div>}
            <div className="cm-tags">
              <span className="cm-chip is-app">{APP_LABEL[block.app] || block.app}{block.app_version ? ` ${block.app_version}` : ""}</span>
              {tags.map((x) => <span key={x} className="cm-chip">#{x}</span>)}
            </div>
          </div>
        </div>

        {!block.meta_only && (
          <div className="cm-facts">
            <span>{t(L, `介绍页 ${block.site_files} 个文件 · ${fmtSize(Number(block.site_bytes) || 0)}`, `Page: ${block.site_files} files · ${fmtSize(Number(block.site_bytes) || 0)}`)}</span>
            <span>{t(L, `合计 ${fmtSize(Number(block.total_bytes) || 0)}`, `Total ${fmtSize(Number(block.total_bytes) || 0)}`)}</span>
          </div>
        )}
        {loggedIn && quota && !quota.unlimited && !block.meta_only && !done && (
          <div className={cx("cm-facts", noRoom && "cm-err")}>
            {noRoom
              ? <>
                  {t(L, `作品空间不够：这个作品 ${fmtSize(total)}，账号剩余 ${fmtSize(Math.max(0, room || 0))}（共 ${fmtSize(quota.storage.limit)}）。删掉不需要的作品、精简工程文件，或升级会员 / 加购空间后再发布。`,
                    `Not enough storage: this post is ${fmtSize(total)} and your account has ${fmtSize(Math.max(0, room || 0))} left (of ${fmtSize(quota.storage.limit)}). Delete posts you don't need, trim the project files, or upgrade / buy more storage, then publish.`)}
                  <Button size="sm" variant="secondary" onClick={() => rpc("communityOpenBuy").catch(() => undefined)}>
                    <ExternalLink size={13} />{t(L, "升级或加购空间", "Upgrade or buy storage")}
                  </Button>
                </>
              : [t(L, `作品空间：已用 ${fmtSize(quota.storage.used)} / 共 ${fmtSize(quota.storage.limit)}`, `Post storage: ${fmtSize(quota.storage.used)} of ${fmtSize(quota.storage.limit)} used`),
                 storageExtraText(quota, L)].filter(Boolean).join(t(L, "，", ". "))}
          </div>
        )}
        {block.meta_only && <div className="cm-facts">{t(L, "只更新标题、介绍和标签，不重新上传页面和文件。", "Only the title, summary and tags change; the page and files stay.")}</div>}

        {files.length > 0 && (
          <ul className="cm-files">
            {files.map((f) => (
              <li key={f.name}><FileArchive size={13} /><span className="tr-mono">{f.name}</span><span className="cm-faint">{fmtSize(f.size)}</span></li>
            ))}
          </ul>
        )}

        {preview && !done && (
          <div className="cm-preview">
            <div className="cm-preview-bar">
              <span className="cm-faint">{t(L, "页面预览", "Page preview")}</span>
              <span className="cm-preview-actions">
                <Button size="sm" variant="ghost" onClick={() => setShowPreview((v) => !v)}>
                  {showPreview ? t(L, "收起", "Hide") : t(L, "展开", "Show")}
                </Button>
                <Button size="sm" variant="ghost" onClick={() => rpc("communityPreview", preview).catch(() => undefined)}>
                  <Eye size={13} />{t(L, "在浏览器中预览", "Open in browser")}
                </Button>
              </span>
            </div>
            {showPreview && frameSrc && (
              <iframe className="cm-frame" src={frameSrc} title="preview"
                sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox allow-forms allow-modals" />
            )}
          </div>
        )}

        {(block.warnings || []).length > 0 && !done && (
          <ul className="cm-warn">
            {(block.warnings as string[]).map((w, i) => <li key={i}><AlertCircle size={12} />{w}</li>)}
          </ul>
        )}

        {prov.host || (prov.tools_used || []).length ? (
          <div className="cm-prov cm-faint">
            {t(L, "来源（自动填写）：", "Provenance (automatic): ")}
            {[prov.host, prov.scene, block.agent_version && `Houdini Agent ${block.agent_version}`].filter(Boolean).join(" · ")}
            {(prov.tools_used || []).length ? t(L, ` · 用到 ${prov.tools_used.length} 个工具`, ` · ${prov.tools_used.length} tools used`) : ""}
          </div>
        ) : null}

        {uploading && (
          <div className="cm-progress">
            <div className="tr-meshy-stage"><span className="shimmer-text">{block.stage || "…"}</span></div>
            <div className="tr-progress"><span style={{ width: `${Math.max(2, Math.min(100, Number(block.progress) || 0))}%` }} /></div>
          </div>
        )}

        {done && (
          <div className="cm-done">
            <a className="cm-link" href={block.post_url} onClick={(e) => { e.preventDefault(); rpc("communityPreview", block.post_url).catch(() => undefined); }}>
              <ExternalLink size={13} />{block.post_url}
            </a>
            <div className="cm-faint">
              {t(L, "已公开，所有人都能看到。", "It's public now.")}
            </div>
          </div>
        )}

        {block.error && !uploading && !done && <div className="cm-err" role="alert">{block.error}</div>}

        {!done && !uploading && !loggedIn && (
          <div className="cm-login-box">
            <div className="cm-faint">{t(L, `登录社区账号后才能${verb}：`, `Sign in to your community account to ${verb.toLowerCase()}:`)}</div>
            <CommunityLogin compact account={acct} />
          </div>
        )}

        {!done && (
          <div className="tr-card-actions">
            {loggedIn && !uploading && <span className="cm-faint cm-who">{t(L, "以", "As")} {acct.user?.name || "?"}</span>}
            <Button size="sm" variant="ghost" onClick={() => rpc("communityCancel", cid).catch(() => undefined)}>
              {uploading ? t(L, "停止上传", "Stop upload") : t(L, "取消", "Cancel")}
            </Button>
            {!uploading && (
              <Button size="sm" variant="primary" disabled={!loggedIn || noRoom} onClick={() => rpc("communityPublish", cid).catch(() => undefined)}>
                <CloudUpload size={13} />{verb}
              </Button>
            )}
            {uploading && <Spinner size={13} />}
          </div>
        )}
      </div>
    </div>
  );
});
