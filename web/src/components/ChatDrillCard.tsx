import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { ApiError, api, post } from "../api/client";
import type { DrillCurrent } from "../api/types";
import { AnswerInput, isComplete, type Answer } from "./AnswerInput";
import { Markdown } from "./Markdown";

// Thẻ lượt luyện thêm mở từ khung trợ lý. Thẻ mới nhất của mạch là khung "sống": làm, nộp, gợi ý, câu tiếp theo
// ngay trong chat (cùng lượt với trang /drill). Thẻ cũ hoặc lượt đã đổi: chỉ hiện dòng dẫn sang trang Luyện thêm.
export function ChatDrillCard({ drillId, label, live }: { drillId: string; label: string; live: boolean }) {
  const [d, setD] = useState<DrillCurrent | null>(null);
  const [answer, setAnswer] = useState<Answer>(null);
  const [hint, setHint] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const sending = useRef(false);
  const load = useCallback(async () => {
    try { setD(await api<DrillCurrent>("/drills/current")); setErr(null); } catch (e) { setErr((e as Error).message); }
  }, []);
  useEffect(() => { if (live) void load(); }, [live, load]);
  const qid = d?.question?.exercise_id;
  useEffect(() => { setAnswer(null); setHint(null); }, [qid]);

  if (!live || (d && d.drill_id !== drillId)) {
    return <div className="chat-drill old">Lượt luyện “{label}”: <Link to="/drill">xem ở trang Luyện thêm</Link></div>;
  }
  if (!d) return <div className="chat-drill">{err ? <span className="error-inline">{err}</span> : "Đang tải bài luyện…"}</div>;

  const act = async (fn: () => Promise<unknown>) => {
    if (sending.current) return;
    sending.current = true; setBusy(true); setErr(null);
    try { await fn(); await load(); }
    catch (e) { if (e instanceof ApiError && e.status === 409) await load(); else setErr((e as Error).message); }
    finally { sending.current = false; setBusy(false); }
  };
  const q = d.question, r = d.review;
  return (
    <div className="chat-drill" aria-label={`Bài luyện ${label}`}>
      <div className="spread small"><b>Luyện “{d.skill?.label ?? label}”</b><span className="muted xs">bài {Math.min(d.progress.step + (r ? 0 : 1), d.progress.k)}/{d.progress.k}</span></div>
      {d.mode === "question" && q && (
        <>
          {q.type !== "choose" && q.type !== "order" && <p className="ex-prompt sm" lang="en">{q.prompt}</p>}
          {q.type === "choose" && <p className="small">Câu nào viết đúng?</p>}
          <AnswerInput type={q.type} prompt={q.prompt} options={q.options} value={answer} onChange={setAnswer} disabled={busy}
            onSubmit={() => void act(() => post("/drills/submit", { exercise_id: q.exercise_id, answer: q.type === "fix" ? ((answer as string) ?? q.prompt) : answer }))} />
          {hint && <div className="hint-box"><b>💡 Gợi ý</b><Markdown text={hint} /></div>}
          <div className="row">
            <button className="btn sm ghost" disabled={busy || (q.hinted && !!hint)}
              onClick={() => void act(async () => { const h = await post<{ text: string }>("/drills/hint", { exercise_id: q.exercise_id }); setHint(h.text); })}>💡 Gợi ý</button>
            <button className="btn sm" disabled={busy || !isComplete(q.type, q.options, answer, q.prompt)}
              onClick={() => void act(() => post("/drills/submit", { exercise_id: q.exercise_id, answer: q.type === "fix" ? ((answer as string) ?? q.prompt) : answer }))}>
              {busy ? "Đang chấm…" : "Nộp đáp án"}</button>
          </div>
        </>
      )}
      {d.mode === "review" && r && (
        <>
          <p className={r.correct ? "good" : "bad"}><b>{r.correct ? "Đúng rồi!" : "Chưa đúng."}</b> Đáp án: <span lang="en">{r.key}</span></p>
          <div className="small"><Markdown text={r.explain} /></div>
          <button className="btn sm" disabled={busy} onClick={() => void act(() => post("/drills/next"))}>{r.is_last ? "Xem tổng kết" : "Câu tiếp theo"}</button>
        </>
      )}
      {d.mode === "done" && d.summary && (
        <p className="small">Xong lượt: đúng {d.summary.correct}/{d.summary.n} bài. <Link to="/drill">Xem tổng kết</Link></p>
      )}
      {err && <p className="error-inline" role="alert">{err}</p>}
    </div>
  );
}
