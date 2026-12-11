import type { StageStep } from "../api/types";

// "Bài 4/10" + thanh tiến độ + chuỗi chấm nhỏ (đúng / sai / hiện tại / chưa làm).
export function ProgressHeader({ stage, step, k, steps, reviewing }: { stage: number; step: number; k: number; steps: StageStep[]; reviewing: boolean }) {
  const shown = reviewing ? step : step + 1;
  return (
    <div className="ph">
      <div className="spread">
        <b>Chặng {stage}</b>
        <span className="num small"><b>Bài {Math.min(shown, k)}</b>/{k}</span>
      </div>
      <div className="ph-bar"><i style={{ width: `${(step / k) * 100}%` }} /></div>
      <div className="ph-dots" aria-hidden>
        {Array.from({ length: k }, (_, i) => {
          const s = steps[i];
          const cls = s ? (s.correct ? "r" : "w") : i === step && !reviewing ? "c" : "";
          return <span key={i} className={cls} />;
        })}
      </div>
    </div>
  );
}
