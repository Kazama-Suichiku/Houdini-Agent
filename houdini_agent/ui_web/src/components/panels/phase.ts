// Agent 运行阶段（statusPhase）→ 给人看的文字：thinking / generating / planning / compacting / tool:<名字>
import { t, type useLang } from "../../hooks";

export function phaseText(phase: string, lang: ReturnType<typeof useLang>): string {
  if (phase === "thinking") return t(lang, "思考中…", "Thinking…");
  if (phase === "generating") return t(lang, "生成回复中…", "Generating…");
  if (phase === "planning") return t(lang, "规划中…", "Planning…");
  if (phase === "compacting") return t(lang, "正在压缩会话…", "Compacting session…");
  if (phase.startsWith("tool:")) return t(lang, `正在运行 ${phase.slice(5)}`, `Running ${phase.slice(5)}`);
  return phase || t(lang, "Agent 执行中…", "Agent running…");
}
