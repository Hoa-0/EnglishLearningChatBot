// Ô viết có đếm từ trực tiếp: đỏ khi chưa đủ, xanh ngọc trong khoảng khuyến nghị, cam khi dài hơn.
export const countWords = (t: string) => t.trim().split(/\s+/).filter(Boolean).length;

export function EssayEditor({ value, onChange, min, max, hardMax, disabled }:
  { value: string; onChange: (v: string) => void; min: number; max: number; hardMax: number; disabled?: boolean }) {
  const n = countWords(value);
  const scale = max * 1.3;
  const tone = n < min ? "low" : n <= max ? "ok" : "high";
  const msg = n < min ? `Cần thêm ${min - n} từ nữa (tối thiểu ${min}).`
    : n <= max ? "Độ dài vừa đẹp." : n <= hardMax ? `Hơi dài: bài vẫn được chấm, nhưng nên giữ trong ${min}–${max} từ.` : `Quá dài: tối đa ${hardMax} từ.`;
  return (
    <div className="stack">
      <label htmlFor="essay" className="sr-only">Bài viết của bạn</label>
      <textarea id="essay" className="editor" value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled}
        placeholder="Start writing your paragraph here…" spellCheck={false} lang="en" />
      <div className="counter" aria-live="polite">
        <div className="counter-track">
          <div className="counter-zone" style={{ left: `${(min / scale) * 100}%`, width: `${((max - min) / scale) * 100}%` }} />
          <div className={`counter-fill ${tone}`} style={{ width: `${Math.min(100, (n / scale) * 100)}%` }} />
        </div>
        <div className="spread small"><span className="num"><b>{n}</b> từ</span><span className="muted">{msg}</span></div>
      </div>
    </div>
  );
}
