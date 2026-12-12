import type { Cefr } from "../api/types";

const pct = (x: number) => `${Math.round(x * 100)}%`;

// Ước lượng trình độ viết theo CEFR, luôn dạng khoảng (sai số của mô hình chấm và của nhãn người chấm đều lớn).
export function CefrBadge({ cefr, test }: { cefr: Cefr; test: { within_interval: number; n: number } | null }) {
  const range = cefr.low === cefr.high ? null : `${cefr.low} – ${cefr.high}`;
  return (
    <div className="cefr" aria-label={`Ước lượng trình độ viết: khoảng ${cefr.label}${range ? `, từ ${range}` : ""}`}>
      <div className="cefr-main">
        <span className="cefr-k">Ước lượng trình độ viết</span>
        <span className="cefr-v">khoảng <b>{cefr.label}</b>{range && <span className="cefr-r"> ({range})</span>}</span>
      </div>
      <p className="cefr-note">
        Theo thang CEFR, suy ra từ điểm sáu mặt của bài này — không phải kết quả thi.
        {test && <> Khi thử trên {test.n} bài có người chấm, cấp thật nằm trong khoảng ước lượng ở {pct(test.within_interval)} số bài.</>}
      </p>
    </div>
  );
}

// Chế độ kỹ thuật: xác suất từng nấc.
export function CefrProbs({ probs, low, high }: { probs: Record<string, number>; low: string; high: string }) {
  const lv = Object.keys(probs);
  const lo = lv.indexOf(low), hi = lv.indexOf(high);
  return (
    <div className="cefr-probs">
      {lv.map((l, i) => (
        <div key={l} className={`cp-row ${i >= lo && i <= hi ? "in" : ""}`}>
          <span className="cp-l">{l}</span>
          <span className="cp-bar"><i style={{ width: `${probs[l] * 100}%` }} /></span>
          <span className="cp-v">{probs[l].toFixed(3)}</span>
        </div>
      ))}
    </div>
  );
}
