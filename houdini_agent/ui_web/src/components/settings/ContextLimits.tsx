// 设置 › 模型与供应商 › 上下文上限：按模型改上下文窗口，写进 config/context_limits.json（也可以直接改那个文件）
import { useEffect, useMemo, useRef, useState } from "react";
import { FileCog, RotateCcw, Search } from "lucide-react";
import { Button, IconButton, cx } from "../ui";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { Section, TextInput } from "../dialogs/kit";
import { openDialog, rpc, useRpc } from "../dialogs/rpc";

interface LimitRow { model: string; default: number; override: number }
interface LimitGroup { key: string; name: string; rows: LimitRow[] }
interface LimitData { groups: LimitGroup[]; error: string; current: { provider: string; model: string } }

/** 列出全部模型的上限：供应商模型太多时（OpenRouter）只列改过的和当前的，其余靠搜索 */
const LIST_ALL = 30;

/** 1005000 → 1005K，1000000 → 1M；输入框里用小写 */
export function fmtLimit(n: number, input = false) {
  if (!n) return "";
  const s = n % 1_000_000 === 0 ? `${n / 1_000_000}M` : n % 1000 === 0 ? `${n / 1000}K` : String(n);
  return input ? s.toLowerCase() : s;
}

let pendingFocus = false;

/** 打开设置并定位到「上下文上限」（模型选择器里的「修改上下文上限…」用） */
export function openContextLimits() {
  pendingFocus = true;
  openDialog("settings", { page: "models" });
}

function LimitInput({ group, row, onSaved }: { group: string; row: LimitRow; onSaved: () => void }) {
  const lang = useLang();
  const shown = fmtLimit(row.override, true);
  const [text, setText] = useState(shown);
  const [err, setErr] = useState("");
  useEffect(() => setText(shown), [shown]);
  const save = (v: string) => {
    if (v.trim() === shown) { setText(shown); setErr(""); return; }
    rpc<{ ok: boolean; error?: string }>("setContextLimit", group, row.model, v.trim()).then((r) => {
      if (r && r.ok) { setErr(""); onSaved(); } else setErr(r?.error || t(lang, "没有保存", "Not saved"));
    });
  };
  return (
    <>
    <div className="cl-ctl">
      <TextInput mono className={cx("cl-input", err && "is-bad")} value={text}
        placeholder={fmtLimit(row.default, true) || t(lang, "默认", "default")}
        aria-label={t(lang, `${row.model} 的上下文上限`, `Context limit for ${row.model}`)}
        onChange={(e) => { setText(e.target.value); setErr(""); }}
        onBlur={(e) => save(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") (e.target as HTMLInputElement).blur();
          if (e.key === "Escape") { setText(shown); setErr(""); e.stopPropagation(); }
        }} />
      <span className="cl-reset">
        {row.override > 0 && (
          <IconButton size="sm" icon={<RotateCcw />} label={t(lang, "恢复默认", "Reset to default")} onClick={() => save("")} />
        )}
      </span>
    </div>
    {err && <div className="cl-err">{err}</div>}
    </>
  );
}

export function ContextLimitsSection() {
  const lang = useLang();
  const provider = useCtl<string>("provider");
  const model = useCtl<string>("model");
  const updatedAt = useCtl<string>("modelsUpdatedAt");
  const { data, reload } = useRpc<LimitData>("contextLimitItems", [],
    { groups: [], error: "", current: { provider: "", model: "" } }, { deps: [provider, model, updatedAt, lang] });
  const [q, setQ] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!pendingFocus) return;
    pendingFocus = false;
    requestAnimationFrame(() => ref.current?.scrollIntoView({ block: "start", behavior: "smooth" }));
  }, []);

  const total = data.groups.reduce((n, g) => n + g.rows.length, 0);
  const groups = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return data.groups.map((g) => {
      const isCur = (r: LimitRow) => g.key === data.current.provider && r.model === data.current.model;
      const rows = needle ? g.rows.filter((r) => r.model.toLowerCase().includes(needle))
        : g.rows.length <= LIST_ALL ? g.rows : g.rows.filter((r) => r.override > 0 || isCur(r));
      return { ...g, rows, hidden: needle ? 0 : g.rows.length - rows.length, isCur };
    }).filter((g) => g.rows.length > 0 || (!needle && g.hidden > 0));
  }, [data, q]);

  return (
    <div ref={ref}>
      <Section title={t(lang, "上下文上限", "Context limits")}
        actions={<Button size="sm" variant="ghost" onClick={() => rpc("openContextLimitsFile")}><FileCog size={13} />{t(lang, "打开配置文件", "Open config file")}</Button>}>
        <p className="cl-intro">
          {t(lang, "订阅默认给的窗口可能比账号实际能用的小，可以按模型改。填 1005k、1m 这样的数，留空用默认值，发下一条消息时生效。写得比实际能用的大，长对话会被拒绝；上下文越大也越耗额度。",
            "A subscription's default window can be smaller than what your account allows. Enter a value like 1005k or 1m per model, or leave it empty for the default. It applies from your next message. Setting more than your account allows makes long chats fail, and a larger context uses more quota.")}
        </p>
        {data.error && (
          <div className="cl-file-err">
            {t(lang, "配置文件里有写错的地方，没有生效：", "Part of the config file is invalid and was ignored: ")}{data.error}
          </div>
        )}
        {total > LIST_ALL && (
          <label className="cl-search">
            <Search size={13} />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t(lang, "搜索模型", "Search models")} spellCheck={false} />
          </label>
        )}
        {groups.length === 0 ? (
          <div className="cl-empty">
            {q ? t(lang, "没有匹配的模型。", "No matching models.")
              : t(lang, "还没有能用的供应商。登录订阅或填好 API Key 后，这里会列出它的模型。", "No provider is set up yet. Sign in to a subscription or add an API key and its models appear here.")}
          </div>
        ) : (
          <div className="kit-list cl-list">
            {groups.map((g) => (
              <div key={g.key} className="cl-group">
                <div className="cl-group-head">{g.name}</div>
                {g.rows.map((r) => (
                  <div key={r.model} className={cx("cl-row", g.isCur(r) && "is-current")}>
                    <div className="cl-name">
                      <span className="kit-mono">{r.model === "*" ? t(lang, "所有模型", "All models") : r.model}</span>
                      {g.isCur(r) && <span className="cl-tag">{t(lang, "正在用", "In use")}</span>}
                    </div>
                    <div className="cl-default">
                      {r.default ? t(lang, `默认 ${fmtLimit(r.default)}`, `Default ${fmtLimit(r.default)}`) : ""}
                    </div>
                    <LimitInput group={g.key} row={r} onSaved={reload} />
                  </div>
                ))}
                {g.hidden > 0 && (
                  <div className="cl-more">
                    {t(lang, `还有 ${g.hidden} 个模型，搜索可以找到。`, `${g.hidden} more models; search to find them.`)}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Section>
    </div>
  );
}
