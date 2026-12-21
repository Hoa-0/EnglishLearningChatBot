import type { ExerciseType } from "../api/types";
import { fixStart, focusParts } from "./ExercisePrompt";

export type Answer = number | string | string[] | null;

// Ô trả lời theo dạng bài. choose/mcq4 trả chỉ số phương án; fill/fix trả chuỗi; order trả các câu theo thứ tự chọn.
export function AnswerInput({ type, prompt, options, value, onChange, onSubmit, disabled }:
  { type: ExerciseType; prompt: string; options: string[] | null; value: Answer; onChange: (v: Answer) => void; onSubmit: () => void; disabled?: boolean }) {
  const enter = (e: React.KeyboardEvent) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); onSubmit(); } };
  if (type === "choose" || type === "mcq4") {
    return (
      <div className={`options ${type}`} role="radiogroup" aria-label="Các phương án">
        {(options ?? []).map((o, i) => (
          <button key={i} role="radio" aria-checked={value === i} className={`option ${value === i ? "picked" : ""}`} disabled={disabled}
            onClick={() => onChange(i)} onKeyDown={(e) => { if (e.key === "Enter" && value === i) onSubmit(); }}>
            <span className="option-key" aria-hidden>{String.fromCharCode(65 + i)}</span><span lang="en">{o}</span>
          </button>
        ))}
      </div>
    );
  }
  if (type === "fill") {
    return (
      <label className="stack" style={{ gap: 6 }}>
        <span className="muted small">Từ điền vào chỗ trống</span>
        <input className="input answer-input" lang="en" autoFocus value={(value as string) ?? ""} disabled={disabled}
          onChange={(e) => onChange(e.target.value)} onKeyDown={enter} placeholder="Gõ một từ…" autoComplete="off" spellCheck={false} />
      </label>
    );
  }
  if (type === "fix") {
    return (
      <label className="stack" style={{ gap: 6 }}>
        <span className="muted small">{focusParts(type, prompt) ? "Sửa phần in đậm rồi nộp" : "Sửa trực tiếp câu dưới đây rồi nộp"}</span>
        <textarea className="input answer-input fix" lang="en" autoFocus rows={focusParts(type, prompt) ? 1 : 2} value={(value as string) ?? fixStart(type, prompt)} disabled={disabled}
          onChange={(e) => onChange(e.target.value)} onKeyDown={enter} spellCheck={false} />
        {isUnchangedFix(type, prompt, value) && (
          <span className="small unchanged-note" role="status">Bạn chưa sửa gì trong câu. Nộp ngay thì bài được tính là chưa đúng.</span>
        )}
      </label>
    );
  }
  const picked = (value as string[]) ?? [];
  return (
    <div className="stack">
      <span className="muted small">Bấm lần lượt các câu theo đúng thứ tự (bấm lại để bỏ chọn).</span>
      <ol className="order-picked" aria-label="Thứ tự bạn đã chọn">
        {picked.length === 0 && <li className="muted small empty">Chưa chọn câu nào</li>}
        {picked.map((s, i) => <li key={s}><button className="order-item on" disabled={disabled} onClick={() => onChange(picked.filter((x) => x !== s))}><b>{i + 1}</b><span lang="en">{s}</span></button></li>)}
      </ol>
      <div className="order-pool">
        {(options ?? []).filter((o) => !picked.includes(o)).map((o) => (
          <button key={o} className="order-item" disabled={disabled} onClick={() => onChange([...picked, o])}><span lang="en">{o}</span></button>
        ))}
      </div>
    </div>
  );
}

export function isComplete(type: ExerciseType, options: string[] | null, v: Answer, prompt: string) {
  if (type === "choose" || type === "mcq4") return typeof v === "number";
  if (type === "order") return Array.isArray(v) && v.length === (options?.length ?? 0);
  if (type === "fix") return ((v as string) ?? fixStart(type, prompt)).trim().length > 0;
  return typeof v === "string" && v.trim().length > 0;
}

// Ô sửa câu còn nguyên như đề: nộp là chắc chắn sai, nên nhắc trước khi người học bấm Nộp.
export function isUnchangedFix(type: ExerciseType, prompt: string, v: Answer) {
  if (type !== "fix") return false;
  const norm = (x: string) => x.trim().replace(/\s+/g, " ");
  return norm((v as string) ?? fixStart(type, prompt)) === norm(fixStart(type, prompt));
}
