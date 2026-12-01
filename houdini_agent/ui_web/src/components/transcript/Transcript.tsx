import { useApp } from "../../store";

export function Transcript() {
  const rows = useApp((s) => s.rows);
  return (
    <div style={{ flex: 1, overflow: "auto", padding: 24 }}>
      {rows.map((r) => (
        <pre key={r.index} style={{ whiteSpace: "pre-wrap", fontSize: 12 }}>
          {r.type}: {String(r.payload.text || r.blocks.map((b) => b.kind).join(", "))}
        </pre>
      ))}
    </div>
  );
}
