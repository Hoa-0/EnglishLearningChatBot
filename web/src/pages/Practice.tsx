import { useCallback, useEffect, useRef, useState } from "react";
import { Navigate } from "react-router";
import { ApiError, post } from "../api/client";
import { useApi } from "../api/useApi";
import type { Current, JourneyResponse, Review } from "../api/types";
import { AnswerInput, isComplete, type Answer } from "../components/AnswerInput";
import { Button } from "../components/Button";
import { ChatDrawer } from "../components/ChatDrawer";
import { FeedbackSheet } from "../components/FeedbackSheet";
import { Markdown } from "../components/Markdown";
import { Pill } from "../components/Pill";
import { ProgressHeader } from "../components/ProgressHeader";
import { ErrorState, Loading } from "../components/States";
import { TechPanel, f2 } from "../components/TechPanel";
import { useAppData } from "../state/app";
import { StageSummary } from "./StageSummary";

export function Practice() {
  const { meta, reloadMe } = useAppData();
  const cur = useApi<Current>("/journey/current");
  const journey = useApi<JourneyResponse>("/journey");
  const [answer, setAnswer] = useState<Answer>(null);
  const [busy, setBusy] = useState(false);
  const [hintBusy, setHintBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [chatOpen, setChatOpen] = useState(false);
  const [ask, setAsk] = useState<{ label: string; intent: string } | null>(null);
  const submitting = useRef(false);
  const c = cur.data;
  const q = c?.question;
  const qid = q?.exercise_id;

  useEffect(() => { setAnswer(null); setErr(null); }, [qid]);
  const refresh = useCallback(async () => { await Promise.all([cur.reload(), journey.reload()]); }, [cur, journey]);

  if (cur.error) return <ErrorState message={cur.error.message} />;
  if (!c || !meta) return <Loading />;
  if (c.mode === "none") return <Navigate to="/journey" replace />;
  if (c.mode === "stage_done") return <StageSummary />;

  const stage = journey.data?.stages.at(-1);
  const steps = stage?.steps ?? [];
  const review: Review | null = c.review;
  const shown = q ?? null;
  const hintMsgs = c.chat.filter((m) => m.kind === "hint" && m.role === "assistant");
  const explain = c.chat.find((m) => m.kind === "explain") ?? null;
  const step = review ? review.step : q!.step;

  const submit = async () => {
    if (!q || submitting.current || !isComplete(q.type, q.options, answer, q.prompt)) return;
    submitting.current = true; setBusy(true); setErr(null);
    try {
      const a = q.type === "fix" ? ((answer as string) ?? q.prompt) : answer;
      await post<Review>("/journey/submit", { exercise_id: q.exercise_id, answer: a });
      await refresh();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) await refresh();   // bài đã đổi (nộp hai lần, tab khác): tải lại
      else setErr((e as Error).message);
    } finally { submitting.current = false; setBusy(false); }
  };
  const hint = async () => {
    if (!q) return;
    setHintBusy(true);
    try { await post("/journey/hint", { exercise_id: q.exercise_id }); await cur.reload(); }
    catch (e) { if (e instanceof ApiError && e.status === 409) await refresh(); else setErr((e as Error).message); }
    finally { setHintBusy(false); }
  };
  const next = async () => {
    setBusy(true); setErr(null);
    try { await post("/journey/next"); await refresh(); await reloadMe(); window.scrollTo({ top: 0 }); }
    catch (e) { if (e instanceof ApiError && e.status === 409) await refresh().catch(() => undefined); else setErr(e instanceof ApiError ? e.message : "Không chuyển được sang câu tiếp theo. Hãy thử lại."); }
    finally { setBusy(false); }
  };

  const ex = review ?? shown!;
  return (
    <div className={`practice ${review ? "with-sheet" : ""}`}>
      <ProgressHeader stage={stage?.index ?? 1} step={c.progress.step} k={c.progress.k} steps={steps} reviewing={!!review} />
      <section className="ex-card">
        <div className="row">
          <Pill>{ex.skill.label}</Pill>
          <span className="muted small">{ex.type_label}</span>
        </div>
        {ex.type !== "choose" && ex.type !== "order" && <p className="ex-prompt" lang="en">{ex.prompt}</p>}
        {ex.type === "choose" && <p className="ex-prompt small-q">Câu nào viết đúng?</p>}
        {q && !review && (
          <>
            <AnswerInput type={q.type} prompt={q.prompt} options={q.options} value={answer} onChange={setAnswer} onSubmit={() => void submit()} disabled={busy} />
            {hintMsgs.length > 0 && (
              <div className="hint-box"><b>💡 Gợi ý</b><Markdown text={hintMsgs[hintMsgs.length - 1].text} /></div>
            )}
            {err && <div className="error-box">{err}</div>}
            <div className="spread">
              <Button variant="ghost" onClick={() => void hint()} disabled={q.hinted || hintBusy || busy}>
                {q.hinted ? "Đã dùng gợi ý" : hintBusy ? "Đang soạn gợi ý…" : "💡 Gợi ý"}
              </Button>
              <Button variant="primary" size="lg" onClick={() => void submit()} disabled={busy || !isComplete(q.type, q.options, answer, q.prompt)}>
                {busy ? "Đang chấm…" : "Nộp đáp án"}
              </Button>
            </div>
            {q.hinted && <p className="muted xs">Đã dùng gợi ý: lần làm này cập nhật mức nắm vững với trọng số {Math.round(meta.app.hint_weight * 100)}%.</p>}
          </>
        )}
        {review && (ex.type === "choose" || ex.type === "mcq4") && (
          <div className={`options ${ex.type}`}>{(ex.options ?? []).map((o, i) => <div key={i} className={`option static ${o === review.key ? "is-key" : ""}`}><span className="option-key">{String.fromCharCode(65 + i)}</span><span lang="en">{o}</span></div>)}</div>
        )}
        {review && err && <div className="error-box" role="alert">{err}</div>}
        <p className="muted xs">Nguồn: {shown?.source_label ?? "kho bài tập"}</p>
      </section>
      {q && !review && (
        <TechPanel title="Vì sao bài này">
          <dl className="kv">
            <dt>KC</dt><dd>{q.tech.kc}</dd><dt>tác tử</dt><dd>{q.tech.agent} ({q.tech.policy})</dd>
            <dt>độ khó</dt><dd>{f2(q.tech.difficulty)}</dd><dt>mastery</dt><dd>{f2(q.tech.mastery)}</dd>
          </dl>
          <p style={{ marginTop: 10 }}>{q.tech.reason}</p>
        </TechPanel>
      )}
      {review && (
        <FeedbackSheet review={review} explain={explain} busy={busy} onNext={() => void next()}
          onAsk={(s) => { setAsk(s); setChatOpen(true); }} />
      )}
      <ChatDrawer open={chatOpen} onClose={() => { setChatOpen(false); void cur.reload(); }} context={{ kind: "exercise", step }} ask={ask} onAsked={() => setAsk(null)} />
    </div>
  );
}
