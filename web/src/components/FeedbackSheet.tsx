import { motion, useReducedMotion } from "framer-motion";
import type { ChatMsg, ReviewCore } from "../api/types";
import { AssistantText } from "./ChatDrawer";
import { Button } from "./Button";
import { SkillMeter } from "./SkillMeter";
import { TechPanel, f3 } from "./TechPanel";
import { diffWords } from "./diff";
import { focusParts } from "./ExercisePrompt";

// Câu mẫu của trợ lý mở đầu bằng "Bạn trả lời" / "Đáp án đúng" — trong khung này đã hiện ở trên nên bỏ đi.
function trimRepeat(text: string) {
  return text.split(/\n\s*\n/).filter((p) => !/^(Bạn trả lời|Đáp án đúng)\s*:/.test(p.trim())).join("\n\n");
}

function KeyText({ review }: { review: ReviewCore }) {
  // Bài phần in đậm: cả câu với phần đã sửa được tô.
  const f = focusParts(review.type, review.prompt);
  if (f) return <span lang="en">{f[0]}<ins className="good">{review.key}</ins>{f[2]}</span>;
  // Bài sửa câu: tô các từ của đáp án khác câu sai (chỗ sửa).
  if (review.type === "fix" && !review.key.includes("\n")) {
    return <span lang="en">{diffWords(review.prompt, review.key).map((w, i) => <span key={i}>{i > 0 && " "}{w.changed ? <ins className="good">{w.text}</ins> : w.text}</span>)}</span>;
  }
  return <span lang="en" style={{ whiteSpace: "pre-line" }}>{review.key}</span>;
}

// Khung phản hồi trượt lên sau khi nộp: đúng/sai, đáp án, giải thích (câu mẫu trước, lời Qwen sau có nhãn),
// thay đổi nấc kỹ năng, câu hỏi gợi ý cho trợ lý (nếu có), nút sang bài sau.
export function FeedbackSheet({ review, explain, onNext, onAsk, busy, lastLabel = "Xem tổng kết chặng" }:
  { review: ReviewCore; explain: ChatMsg | null; onNext: () => void; onAsk?: (s: { label: string; intent: string }) => void;
    busy: boolean; lastLabel?: string }) {
  const reduce = useReducedMotion();
  const ok = review.correct;
  const m = review.mastery;
  const change = m.change === "up" ? "▲ Lên một nấc" : m.change === "down" ? "▼ Xuống một nấc" : "Giữ nguyên nấc";
  return (
    <motion.section className={`sheet ${ok ? "ok" : "bad"}`} role="region" aria-live="polite" aria-label="Kết quả bài vừa nộp"
      initial={{ y: reduce ? 0 : "100%", opacity: reduce ? 0 : 1 }} animate={{ y: 0, opacity: 1 }} transition={{ duration: reduce ? 0.01 : 0.25, ease: [0.2, 0.7, 0.2, 1] }}>
      <div className="sheet-in">
        <div className="sheet-head">
          <span className="sheet-icon" aria-hidden>{ok ? "✓" : "✗"}</span>
          <div>
            <h2>{ok ? "Chính xác!" : "Chưa đúng — không sao, xem lại nhé"}</h2>
            {review.hinted && <p className="small">Bạn đã dùng gợi ý nên lần này mức nắm vững chỉ cập nhật {Math.round(review.hint_weight * 100)}% so với bình thường.</p>}
          </div>
        </div>
        <div className="sheet-grid">
          <div className="stack">
            {!ok && review.your_answer && <div className="ans"><span className="ans-label">Bạn trả lời</span><span lang="en" style={{ whiteSpace: "pre-line" }}>{review.your_answer}</span></div>}
            <div className="ans right"><span className="ans-label">Đáp án đúng</span><KeyText review={review} /></div>
            {explain && <div className="explain"><AssistantText text={trimRepeat(explain.text)} /></div>}
          </div>
          <div className="stack">
            <div className="sheet-skill">
              <b>{review.skill.label}</b>
              <SkillMeter level={m.level_after.level} from={m.level_before.level} label={m.level_after.label} need={m.level_after.need_correct} />
              <span className={`small change ${m.change}`}>{change}</span>
              {review.bkt_note && <span className="muted xs">{review.bkt_note}</span>}
            </div>
            {onAsk && review.suggestions && review.suggestions.length > 0 && (
              <div className="stack" style={{ gap: 8 }}>
                <span className="muted small">Hỏi trợ lý</span>
                <div className="chips">{review.suggestions.map((s) => <button key={s.intent} className="chip" onClick={() => onAsk(s)}>{s.label}</button>)}</div>
              </div>
            )}
          </div>
        </div>
        <TechPanel title="Cập nhật BKT">
          <dl className="kv">
            <dt>KC</dt><dd>{review.tech.kc}</dd>
            <dt>mastery</dt><dd>{f3(m.before)} → {f3(m.after)} ({m.delta >= 0 ? "+" : ""}{f3(m.delta)})</dd>
            <dt>tham số</dt><dd>learn {review.tech.bkt.learn}, slip {review.tech.bkt.slip}, guess({review.type}) {review.tech.bkt.guess[review.type] ?? "—"}</dd>
            <dt>gợi ý</dt><dd>{review.hinted ? `có: p ← p + ${review.hint_weight}·(p_BKT − p)` : "không: p ← p_BKT"}</dd>
          </dl>
        </TechPanel>
        <div className="sheet-foot">
          <Button variant="primary" size="lg" onClick={onNext} disabled={busy}>{review.is_last ? lastLabel : "Câu tiếp theo →"}</Button>
        </div>
      </div>
    </motion.section>
  );
}
