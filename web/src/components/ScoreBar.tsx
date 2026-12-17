import { Pill, scoreTone } from "./Pill";

// Thanh điểm thang 1–5, vạch ngưỡng mục tiêu, nhãn bằng lời.
export function ScoreBar({ name, value, label, level, threshold, goal }:
  { name: string; value: number; label: string; level: number; threshold: number; goal?: boolean }) {
  const pct = (v: number) => `${((v - 1) / 4) * 100}%`;
  return (
    <div className="score">
      <div className="score-name">{name}{goal && <span className="sr-only"> (cần luyện)</span>}</div>
      <div className="score-track" role="img" aria-label={`${name}: ${label}`}>
        <div className={`score-fill l${level}`} style={{ width: pct(Math.max(1.05, value)) }} />
        <div className="score-mark" style={{ left: pct(threshold) }} title={`Ngưỡng ${threshold}`} />
      </div>
      <div className="score-tag"><Pill tone={scoreTone(level)}>{label}</Pill></div>
    </div>
  );
}
