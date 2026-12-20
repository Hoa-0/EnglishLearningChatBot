import type { Meta, Scores } from "../api/types";
import { dec2 } from "./format";
import { critLabel } from "../state/app";

// Bảng điểm trước → sau theo tiêu chí (bài viết đầu chặng → bài kiểm tra).
export function CompareScores({ before, after, goals, meta, margin }: { before: Scores; after: Scores; goals: string[]; meta: Meta | null; margin: number }) {
  const crits = meta?.criteria.map((c) => c.code) ?? Object.keys(after);
  return (
    <table className="compare">
      <thead><tr><th>Tiêu chí</th><th>Trước</th><th>Sau</th><th>Thay đổi</th></tr></thead>
      <tbody>
        {crits.map((c) => {
          const d = after[c] - before[c];
          const cls = Math.abs(d) < 0.005 ? "flat" : d > 0 ? "up" : "down";
          return (
            <tr key={c} className={goals.includes(c) ? "goal" : ""}>
              <td>{critLabel(meta, c)}{goals.includes(c) && <> <span className="pill orange">mục tiêu</span></>}</td>
              <td>{dec2(before[c])}</td>
              <td>{dec2(after[c])}</td>
              <td className={`delta ${cls}`}>{cls === "flat" ? "giữ nguyên" : `${d > 0 ? "▲" : "▼"} ${dec2(Math.abs(d))}`}
                {cls !== "flat" && Math.abs(d) < margin && <span className="muted xs"> (nhỏ hơn sai số)</span>}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
