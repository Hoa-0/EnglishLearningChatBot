import { useEffect, useRef } from "react";
import { Link } from "react-router";
import type { Correction, Decision } from "../api/types";
import { useTechMode } from "../state/techMode";
import { AssistantText } from "./ChatDrawer";
import { PracticeButton } from "./PracticeButton";

const OP: Record<string, string> = { R: "thay", M: "thiếu", U: "thừa" };

// Câu mẫu mở đầu bằng chỗ sửa và nguyên nhân — trong thẻ đã hiện ở trên nên bỏ đi.
const trimRepeat = (text: string) =>
  text.split(/\n\s*\n/).filter((p) => !/^(Chỗ sửa|Nguyên nhân thường gặp)\s*:/.test(p.trim())).join("\n\n");

export type Explanation = { text: string; source: "llm" | "template" | null };

// Thẻ của một chỉnh sửa: gốc → đề xuất, kỹ năng, nguyên nhân thường gặp, lỗi hay gợi ý, chấp nhận / bỏ qua,
// giải thích (hiện ngay trong thẻ), luyện thêm kỹ năng này, hỏi thêm trợ lý.
export function CorrectionCard({ edit, num, onDecide, onAsk, onClose, busy, explanation, explaining, explainError, onExplain }:
  { edit: Correction; num?: number; onDecide: (d: Decision) => void; onAsk: () => void; onClose: () => void; busy: boolean;
    explanation: Explanation | null; explaining: boolean; explainError: string | null; onExplain: () => void }) {
  const [tech] = useTechMode();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { ref.current?.querySelector<HTMLButtonElement>(".corr-actions button")?.focus(); }, [edit.index]);
  const ins = !edit.orig, del = !edit.correction;
  const toggle = (d: Exclude<Decision, null>) => onDecide(edit.decision === d ? null : d);
  return (
    <div ref={ref} className={`corr-card g-${edit.group}`} role="dialog" aria-label={`Chỉnh sửa: ${edit.label}`}>
      <div className="spread">
        <span className={`pill ${edit.severity === "error" ? "red" : "gray"}`}>{edit.severity === "error" ? "Lỗi" : "Gợi ý"}{num ? ` ${num}` : ""}</span>
        <button className="btn quiet sm" onClick={onClose} aria-label="Đóng">✕</button>
      </div>
      <div className="corr-change" lang="en">
        {ins ? <><span className="muted">thêm</span> <ins className="good">{edit.correction}</ins></>
          : del ? <><span className="muted">bỏ</span> <del className="bad">{edit.orig}</del></>
          : <><del className="bad">{edit.orig}</del> <span aria-hidden>→</span> <ins className="good">{edit.correction}</ins></>}
      </div>
      <div className="corr-skill"><span className={`dot-g g-${edit.group}`} aria-hidden />{edit.label}</div>
      {edit.cause && <p className="corr-cause"><b>Nguyên nhân thường gặp:</b> {edit.cause}</p>}
      {(edit.grammar_card || edit.vocab_word) && (
        <div className="row corr-links small">
          {edit.grammar_card && edit.kc && <Link to={`/grammar/${edit.kc}`}>Xem thẻ ngữ pháp</Link>}
          {edit.vocab_word && <Link to={`/vocab/${encodeURIComponent(edit.vocab_word)}`}>Xem từ <span lang="en">{edit.vocab_word}</span></Link>}
        </div>
      )}
      <p className="muted xs">{edit.severity === "suggestion"
        ? "Đề xuất của mô hình, mô hình không chắc lắm ở loại lỗi này — hãy tự cân nhắc."
        : "Đề xuất của mô hình sửa lỗi, có thể chưa chính xác."}</p>
      <div className="row corr-actions">
        <button className={`btn sm ${edit.decision === "accept" ? "" : "ghost"}`} disabled={busy} onClick={() => toggle("accept")}
          aria-pressed={edit.decision === "accept"}>✓ Chấp nhận</button>
        <button className={`btn sm ghost ${edit.decision === "ignore" ? "on" : ""}`} disabled={busy} onClick={() => toggle("ignore")}
          aria-pressed={edit.decision === "ignore"}>Bỏ qua</button>
      </div>
      {explanation ? (
        <div className="corr-explain explain" aria-live="polite"><AssistantText text={trimRepeat(explanation.text)} /></div>
      ) : (
        <div className="row corr-more">
          <button className="btn sm ghost" disabled={explaining} onClick={onExplain}>{explaining ? "Đang giải thích…" : "Giải thích"}</button>
          {edit.practice_available && edit.kc && <PracticeButton kc={edit.kc} />}
        </div>
      )}
      {explainError && <p className="error-inline" role="alert">{explainError}</p>}
      <div className="row corr-more">
        {explanation && edit.practice_available && edit.kc && <PracticeButton kc={edit.kc} />}
        <button className="btn quiet sm" onClick={onAsk}>Hỏi thêm trợ lý</button>
      </div>
      {tech && (
        <dl className="kv corr-tech">
          <dt>ERRANT</dt><dd>{edit.type} ({OP[edit.type?.[0]] ?? "?"})</dd>
          <dt>ký tự</dt><dd>{edit.char_start}–{edit.char_end}</dd>
          <dt>KC</dt><dd>{edit.kc ?? "—"}, precision {edit.precision?.toFixed(2) ?? "—"}</dd>
        </dl>
      )}
    </div>
  );
}
