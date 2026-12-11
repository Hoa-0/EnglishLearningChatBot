import type { Meta, TechGraph } from "../api/types";
import { critLabel } from "../state/app";

// Đồ thị 14 KC (SVG tự vẽ): cột theo tiêu chí, xếp sao cho cạnh tiên quyết chạy từ trái sang phải.
// Mũi tên liền: tiên quyết. Nét đứt: tương đồng (dễ nhầm, S-Agent). Viền cam: KC mục tiêu; vòng xanh: đang học.
const ORDER = ["conventions", "grammar", "vocabulary", "phraseology", "syntax", "cohesion"];
const W = 920, H = 430, COLW = W / ORDER.length, R = 26;

export function SkillGraph({ g, meta }: { g: TechGraph; meta: Meta | null }) {
  const pos: Record<string, { x: number; y: number }> = {};
  ORDER.forEach((c, ci) => {
    const ns = g.nodes.filter((n) => n.criterion === c);
    ns.forEach((n, i) => { pos[n.code] = { x: COLW * ci + COLW / 2, y: 90 + (i + 0.5) * ((H - 110) / Math.max(ns.length, 1)) }; });
  });
  const edge = (a: string, b: string, curve: number) => {
    const p = pos[a], q = pos[b];
    const dx = q.x - p.x, dy = q.y - p.y, len = Math.hypot(dx, dy) || 1;
    const sx = p.x + (dx / len) * R, sy = p.y + (dy / len) * R, ex = q.x - (dx / len) * (R + 6), ey = q.y - (dy / len) * (R + 6);
    const mx = (sx + ex) / 2 - (dy / len) * curve, my = (sy + ey) / 2 + (dx / len) * curve;
    return `M ${sx} ${sy} Q ${mx} ${my} ${ex} ${ey}`;
  };
  return (
    <div className="graph-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Đồ thị tiên quyết và tương đồng của 14 kỹ năng">
        <defs>
          <marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0 L10 5 L0 10 z" fill="#8FB3AF" />
          </marker>
        </defs>
        {ORDER.map((c, ci) => (
          <text key={c} x={COLW * ci + COLW / 2} y={34} textAnchor="middle" fill="#8FB3AF" fontSize="13" fontWeight="600">{critLabel(meta, c)}</text>
        ))}
        {g.edges.map((e, i) => e.kind === "prereq"
          ? <path key={i} d={edge(e.from, e.to, 18)} fill="none" stroke="#8FB3AF" strokeWidth="2" markerEnd="url(#arr)" />
          : <path key={i} d={edge(e.from, e.to, -22)} fill="none" stroke="#F2994A" strokeWidth="1.6" strokeDasharray="5 5" opacity=".8" />)}
        {g.nodes.map((n) => {
          const p = pos[n.code];
          const fill = n.p == null ? "#24504C" : `rgba(15,143,134,${0.25 + 0.75 * n.p})`;
          return (
            <g key={n.code} transform={`translate(${p.x} ${p.y})`}>
              <title>{`${n.code} ${n.label}: p = ${n.p?.toFixed(2) ?? "—"}`}</title>
              {n.current && <circle r={R + 9} fill="none" stroke="#5FD3C7" strokeWidth="3" />}
              <circle r={R} fill={fill} stroke={n.goal ? "#F2994A" : "#3A6B66"} strokeWidth={n.goal ? 4 : 2} />
              <text y={-2} textAnchor="middle" fill="#fff" fontSize="13" fontWeight="800">{n.code}</text>
              <text y={13} textAnchor="middle" fill="#E0F1EF" fontSize="11" fontFamily="ui-monospace, Consolas, monospace">{n.p?.toFixed(2) ?? "—"}</text>
            </g>
          );
        })}
      </svg>
      <div className="graph-legend xs">
        <span><svg width="28" height="8"><path d="M0 4 H22" stroke="#8FB3AF" strokeWidth="2" markerEnd="url(#arr)" /></svg>tiên quyết</span>
        <span><svg width="28" height="8"><path d="M0 4 H26" stroke="#F2994A" strokeWidth="2" strokeDasharray="5 4" /></svg>tương đồng (S-Agent)</span>
        <span><svg width="14" height="14"><circle cx="7" cy="7" r="5" fill="none" stroke="#F2994A" strokeWidth="3" /></svg>KC mục tiêu</span>
        <span><svg width="14" height="14"><circle cx="7" cy="7" r="5" fill="none" stroke="#5FD3C7" strokeWidth="2" /></svg>đang học</span>
        <span>độ đậm = mastery p</span>
      </div>
    </div>
  );
}
