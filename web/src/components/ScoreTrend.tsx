import { useState } from "react";
import { dec2 } from "./format";
import { Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { EssayListItem, Meta } from "../api/types";
import { critLabel } from "../state/app";

// Màu đường biểu đồ (đã kiểm bằng validate_palette của skill dataviz: chroma, CVD, tương phản trên nền trắng).
const C_AVG = "#009B8D";
const C_GOAL = "#D9782A";
const KIND = { diagnostic: "Bài đầu", checkpoint: "Kiểm tra", rewrite_legacy: "Viết lại" } as const;

type Row = { name: string; avg: number; goal: number | null; band: [number, number] };

function Tip({ active, payload, goalLabel }: { active?: boolean; payload?: { payload: Row }[]; goalLabel: string | null }) {
  if (!active || !payload?.length) return null;
  const r = payload[0].payload;
  return (
    <div className="chart-tip">
      <b>{r.name}</b>
      <div><i style={{ background: C_AVG }} />Trung bình 6 tiêu chí <span className="num">{dec2(r.avg)}</span></div>
      {goalLabel && r.goal !== null && <div><i style={{ background: C_GOAL }} />{goalLabel} <span className="num">{dec2(r.goal)}</span></div>}
      <div className="muted xs">Dải mờ: ± sai số của mô hình</div>
    </div>
  );
}

// Điểm qua các bài viết: trung bình 6 tiêu chí (+ dải sai số) và tiêu chí mục tiêu. Có bảng thay thế.
export function ScoreTrend({ essays, goal, meta, margin, height = 240 }: { essays: EssayListItem[]; goal: string | null; meta: Meta | null; margin: number; height?: number }) {
  const [table, setTable] = useState(false);
  const crits = meta?.criteria.map((c) => c.code) ?? [];
  const rows: Row[] = essays.map((e, i) => {
    const avg = crits.reduce((a, c) => a + e.scores[c], 0) / Math.max(1, crits.length);
    return { name: `${KIND[e.kind]}${e.kind === "checkpoint" ? ` ${i}` : ""}`, avg, goal: goal ? e.scores[goal] : null, band: [avg - margin, avg + margin] };
  });
  const goalLabel = goal ? critLabel(meta, goal) : null;
  if (essays.length === 0) return <p className="muted">Chưa có bài viết nào.</p>;
  return (
    <div className="stack">
      <div className="spread">
        <div className="legend">
          <span><i style={{ background: C_AVG }} />Trung bình 6 tiêu chí</span>
          {goalLabel && <span><i style={{ background: C_GOAL }} />{goalLabel} (mục tiêu)</span>}
        </div>
        <button className="btn quiet sm" onClick={() => setTable((t) => !t)}>{table ? "Xem biểu đồ" : "Xem dạng bảng"}</button>
      </div>
      {table ? (
        <table className="compare">
          <thead><tr><th>Bài</th><th>Trung bình</th>{goalLabel && <th>{goalLabel}</th>}</tr></thead>
          <tbody>{rows.map((r, i) => <tr key={i}><td>{r.name}</td><td>{dec2(r.avg)}</td>{goalLabel && <td>{r.goal != null ? dec2(r.goal) : ""}</td>}</tr>)}</tbody>
        </table>
      ) : (
        <div style={{ width: "100%", height }}>
          <ResponsiveContainer>
            <ComposedChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: -18 }}>
              <CartesianGrid stroke="#E6EEED" vertical={false} />
              <XAxis dataKey="name" tick={{ fontSize: 12, fill: "#4A5B59" }} tickLine={false} axisLine={{ stroke: "#D5E2E0" }} />
              <YAxis domain={[1, 5]} ticks={[1, 2, 3, 4, 5]} tick={{ fontSize: 12, fill: "#4A5B59" }} tickLine={false} axisLine={false} />
              <Tooltip content={<Tip goalLabel={goalLabel} />} cursor={{ stroke: "#7A8B89", strokeDasharray: "3 3" }} />
              <Area dataKey="band" stroke="none" fill={C_AVG} fillOpacity={0.12} isAnimationActive={false} activeDot={false} />
              <Line dataKey="avg" stroke={C_AVG} strokeWidth={2} dot={{ r: 4, fill: C_AVG, stroke: "#fff", strokeWidth: 2 }} activeDot={{ r: 6 }} isAnimationActive={false} />
              {goal && <Line dataKey="goal" stroke={C_GOAL} strokeWidth={2} dot={{ r: 4, fill: C_GOAL, stroke: "#fff", strokeWidth: 2 }} activeDot={{ r: 6 }} isAnimationActive={false} />}
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}
      <p className="muted xs">Thang 1–5. Mỗi điểm có sai số khoảng ±{dec2(margin)}: chỉ xu hướng qua nhiều bài mới đáng tin.</p>
    </div>
  );
}
