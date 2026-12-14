// Một câu trong lượt học từ vựng: chọn nghĩa (4 phương án) hoặc điền từ vào câu ví dụ; sau khi nộp hiện kết quả.
import { useEffect, useState } from "react";
import type { WordQuestionData, WordReview } from "../api/types";
import { AnswerInput, isComplete, type Answer } from "./AnswerInput";
import { Button } from "./Button";
import { posVi } from "./WordCard";

const pct = (p: number) => `${Math.round(p * 100)}%`;

export function WordQuestion({ question, review, busy, err, onSubmit, onNext }: {
  question: WordQuestionData | null; review: WordReview | null; busy: boolean; err: string | null;
  onSubmit: (a: Answer) => void; onNext: () => void;
}) {
  const [answer, setAnswer] = useState<Answer>(null);
  const q = review ? { ...review.item, step: review.step } : question!;
  useEffect(() => { setAnswer(null); }, [q.step]);
  const submit = () => { if (!review && isComplete(q.type, q.options, answer, q.prompt)) onSubmit(answer); };
  return (
    <section className="ex-card">
      <div className="row"><span className="muted small">{q.kind === "meaning" ? "Chọn nghĩa" : "Điền từ"}</span></div>
      {q.kind === "meaning" ? (
        <div>
          <p className="word-big" lang="en">{q.word}</p>
          <p className="muted small">{posVi(q.pos)} · Nghĩa nào đúng?{q.lang === "en" && " (định nghĩa tiếng Anh)"}</p>
        </div>
      ) : (
        <div className="stack" style={{ gap: 6 }}>
          <p className="ex-prompt" lang="en">{q.prompt}</p>
          {q.hint && <p className="muted small">Gợi ý: bắt đầu bằng chữ <b lang="en">{q.hint.first_letter}</b> — <span lang={q.hint.meaning.lang}>{q.hint.meaning.text}</span></p>}
        </div>
      )}
      {!review ? (
        <>
          <AnswerInput type={q.type} prompt={q.prompt} options={q.options} value={answer} onChange={setAnswer} onSubmit={submit} disabled={busy} />
          {err && <div className="error-box">{err}</div>}
          <div className="row"><Button variant="primary" onClick={submit} disabled={busy || !isComplete(q.type, q.options, answer, q.prompt)}>Nộp đáp án</Button></div>
        </>
      ) : (
        <div className={`word-result ${review.correct ? "ok" : "bad"}`} role="status">
          <p className="word-result-head">{review.correct ? "Đúng rồi!" : "Chưa đúng."}</p>
          {!review.correct && <p>Bạn trả lời: <span lang="en">{review.your_answer ?? "—"}</span></p>}
          <p>Đáp án: <b lang={q.kind === "fill" ? "en" : q.lang}>{review.key}</b>{q.kind === "fill" && review.key.toLowerCase() !== review.word && <> (dạng của <span lang="en">{review.word}</span>)</>}</p>
          <p className="muted small">Mức nắm vững nhóm: {pct(review.mastery.before)} → {pct(review.mastery.after)} ({review.mastery.level_after.label}).
            {!review.correct && " Từ này sẽ được nhắc ôn vào ngày mai."}</p>
          {err && <div className="error-box">{err}</div>}
          <div className="row"><Button variant="primary" onClick={onNext} disabled={busy}>{review.is_last ? "Xem kết quả" : "Câu tiếp theo"}</Button></div>
        </div>
      )}
    </section>
  );
}
