import type { EssayStats } from "../api/types";

const vi = (x: number, d = 1) => x.toFixed(d).replace(".", ",");

// Bốn số thống kê của bài, mỗi số có chú giải ngắn bên dưới.
export function StatsRow({ stats, help }: { stats: EssayStats; help: Record<string, string> }) {
  const items = [
    { k: "words", label: "Số từ", v: String(stats.words) },
    { k: "sentences", label: "Số câu", v: String(stats.sentences) },
    { k: "avg_sentence_len", label: "Từ mỗi câu", v: vi(stats.avg_sentence_len) },
    { k: "mattr", label: "Đa dạng từ vựng", v: stats.mattr === null ? "—" : vi(stats.mattr, 2) },
  ];
  return (
    <dl className="stats-row">
      {items.map((it) => (
        <div key={it.k} className="stat">
          <dt>{it.label}</dt>
          <dd className="num">{it.v}</dd>
          <p className="muted xs">{help[it.k]}</p>
        </div>
      ))}
    </dl>
  );
}
