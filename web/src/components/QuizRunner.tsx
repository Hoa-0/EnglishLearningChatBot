// Phần dùng chung của các màn làm bài ngoài chặng (luyện thêm, kiểm tra đầu vào, ôn tập): thanh tiến độ và thẻ câu hỏi.
import type { ReactNode } from "react";
import type { DrillReview } from "../api/types";
import { AnswerInput, isComplete, type Answer } from "./AnswerInput";
import { Button } from "./Button";
import { Pill } from "./Pill";
import type { ExerciseType, SkillCard } from "../api/types";

export function QuizProgress({ step, k, reviewing, label = "Bài" }: { step: number; k: number; reviewing: boolean; label?: string }) {
  const shown = reviewing ? step : step + 1;
  return (
    <div className="drill-progress" aria-label={`${label} ${shown} trên ${k}`}>
      {Array.from({ length: k }, (_, i) => <span key={i} className={i < step ? "done" : i === step && !reviewing ? "on" : ""} />)}
      <span className="muted small num">{label} {Math.min(shown, k)}/{k}</span>
    </div>
  );
}

interface CardQuestion { type: ExerciseType; type_label: string; prompt: string; options: string[] | null; skill: SkillCard; source_label: string }

// Thẻ câu hỏi: đề, ô trả lời, nút nộp; sau khi nộp hiện phương án đúng (bài chọn). `actions` đặt cạnh nút nộp (vd Gợi ý),
// `children` đặt dưới ô trả lời (vd khung gợi ý).
export function ExerciseCard({ question, review, answer, onAnswer, onSubmit, busy, err, actions, children, badge }: {
  question: CardQuestion | null; review: DrillReview | null; answer: Answer; onAnswer: (a: Answer) => void;
  onSubmit: () => void; busy: boolean; err: string | null; actions?: ReactNode; children?: ReactNode; badge?: ReactNode;
}) {
  const ex = review ?? question!;
  const q = question;
  return (
    <section className="ex-card">
      <div className="row">
        <Pill>{ex.skill.label}</Pill>
        <span className="muted small">{ex.type_label}</span>
        {badge}
      </div>
      {ex.type !== "choose" && ex.type !== "order" && <p className="ex-prompt" lang="en">{ex.prompt}</p>}
      {ex.type === "choose" && <p className="ex-prompt small-q">Câu nào viết đúng?</p>}
      {q && !review && (
        <>
          <AnswerInput type={q.type} prompt={q.prompt} options={q.options} value={answer} onChange={onAnswer} onSubmit={onSubmit} disabled={busy} />
          {children}
          {err && <div className="error-box">{err}</div>}
          <div className="spread">
            {actions ?? <span />}
            <Button variant="primary" size="lg" onClick={onSubmit} disabled={busy || !isComplete(q.type, q.options, answer, q.prompt)}>
              {busy ? "Đang chấm…" : "Nộp đáp án"}
            </Button>
          </div>
        </>
      )}
      {review && (ex.type === "choose" || ex.type === "mcq4") && (
        <div className={`options ${ex.type}`}>{(ex.options ?? []).map((o, i) => <div key={i} className={`option static ${o === review.key ? "is-key" : ""}`}><span className="option-key">{String.fromCharCode(65 + i)}</span><span lang="en">{o}</span></div>)}</div>
      )}
      {review && err && <div className="error-box" role="alert">{err}</div>}
      {q && !review && <p className="muted xs">Nguồn: {q.source_label}</p>}
    </section>
  );
}
