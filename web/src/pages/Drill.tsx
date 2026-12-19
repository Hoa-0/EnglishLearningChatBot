import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { ApiError, post } from "../api/client";
import { useApi } from "../api/useApi";
import type { ChatMsg, DrillCurrent } from "../api/types";
import { AnswerInput, isComplete, type Answer } from "../components/AnswerInput";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { FeedbackSheet } from "../components/FeedbackSheet";
import { Markdown } from "../components/Markdown";
import { Pill } from "../components/Pill";
import { SkillMeter } from "../components/SkillMeter";
import { ErrorState, Loading } from "../components/States";
import { TechPanel, f2 } from "../components/TechPanel";
import { useAppData } from "../state/app";

function Progress({ step, k, reviewing }: { step: number; k: number; reviewing: boolean }) {
  const shown = reviewing ? step : step + 1;
  return (
    <div className="drill-progress" aria-label={`Bài ${shown} trên ${k}`}>
      {Array.from({ length: k }, (_, i) => <span key={i} className={i < step ? "done" : i === step && !reviewing ? "on" : ""} />)}
      <span className="muted small num">Bài {Math.min(shown, k)}/{k}</span>
    </div>
  );
}

function Summary({ d, onAgain, busy }: { d: DrillCurrent; onAgain: () => void; busy: boolean }) {
  const nav = useNavigate();
  const s = d.summary!;
  const lb = s.level_before, la = s.level_after;
  const moved = lb && la ? (la.level > lb.level ? "up" : la.level < lb.level ? "down" : "same") : "same";
  return (
    <div className="stack-lg drill">
      <div className="page-head">
        <h1>Xong lượt luyện thêm: {s.skill.label}</h1>
        <p>Bạn làm đúng {s.correct}/{s.n} bài. Kết quả đã được tính vào mức nắm vững của kỹ năng này.</p>
      </div>
      <Card title="Mức nắm vững">
        <div className="stack">
          <SkillMeter level={la?.level ?? null} from={lb?.level} label={la?.label ?? null} />
          <p className="small">{lb && la ? (moved === "same" ? `Giữ nguyên nấc ${la.label}.`
            : `${moved === "up" ? "Lên" : "Xuống"} từ ${lb.label} thành ${la.label}.`) : null}</p>
        </div>
      </Card>
      <div className="row">
        <Button variant="primary" onClick={onAgain} disabled={busy}>{busy ? "Đang chọn bài…" : "Luyện thêm 5 bài nữa"}</Button>
        <Button variant="ghost" onClick={() => nav("/skills")}>Xem các kỹ năng</Button>
        <Button variant="ghost" onClick={() => nav("/journey")}>Về hành trình</Button>
      </div>
    </div>
  );
}

// Luyện thêm theo kỹ năng: 5 bài của một kỹ năng do người học chọn, ngoài chặng. Sau khi nộp hiện đáp án và lời
// giải thích mẫu (không có trợ lý hội thoại).
export function Drill() {
  const { meta, reloadMe } = useAppData();
  const loc = useLocation();
  const wanted = (loc.state as { wanted?: string } | null)?.wanted;
  const cur = useApi<DrillCurrent>("/drills/current");
  const [answer, setAnswer] = useState<Answer>(null);
  const [busy, setBusy] = useState(false);
  const [hint, setHint] = useState<string | null>(null);
  const [hintBusy, setHintBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const submitting = useRef(false);
  const d = cur.data;
  const q = d?.question;
  const qid = q?.exercise_id;
  useEffect(() => { setAnswer(null); setErr(null); setHint(null); }, [qid]);
  const reload = useCallback(async () => { await cur.reload(); }, [cur]);

  if (cur.error) return <ErrorState message={cur.error.message} />;
  if (!d || !meta) return <Loading />;
  if (d.mode === "none") {
    return (
      <div className="stack-lg">
        <div className="page-head"><h1>Luyện thêm</h1><p>Chọn một kỹ năng để luyện thêm 5 bài ngắn, ngoài chặng đang học.</p></div>
        <p>Bấm <b>Luyện thêm</b> trên thẻ lỗi của bài viết, ở mục tóm tắt lỗi, hoặc ở <Link to="/skills">trang Kỹ năng</Link>.</p>
      </div>
    );
  }
  const again = async () => {
    setBusy(true); setErr(null);
    try { await post("/drills", { kc: d.kc }); await reload(); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  if (d.mode === "done") return <>{err && <div className="error-box">{err}</div>}<Summary d={d} onAgain={() => void again()} busy={busy} /></>;

  const review = d.review;
  const submit = async () => {
    if (!q || submitting.current || !isComplete(q.type, q.options, answer, q.prompt)) return;
    submitting.current = true; setBusy(true); setErr(null);
    try {
      const a = q.type === "fix" ? ((answer as string) ?? q.prompt) : answer;
      await post("/drills/submit", { exercise_id: q.exercise_id, answer: a });
      await reload();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) await reload();
      else setErr((e as Error).message);
    } finally { submitting.current = false; setBusy(false); }
  };
  const askHint = async () => {
    if (!q) return;
    setHintBusy(true);
    try { const r = await post<{ text: string }>("/drills/hint", { exercise_id: q.exercise_id }); setHint(r.text); await reload(); }
    catch (e) { if (e instanceof ApiError && e.status === 409) await reload(); else setErr((e as Error).message); }
    finally { setHintBusy(false); }
  };
  const next = async () => {
    setBusy(true); setErr(null);
    try { await post("/drills/next"); await reload(); await reloadMe(); window.scrollTo({ top: 0 }); }
    catch (e) { if (e instanceof ApiError && e.status === 409) await reload().catch(() => undefined); else setErr(e instanceof ApiError ? e.message : "Không chuyển được sang câu tiếp theo. Hãy thử lại."); }
    finally { setBusy(false); }
  };
  const ex = review ?? q!;
  const explain: ChatMsg | null = review ? { id: 0, role: "assistant", kind: "explain", text: review.explain, source: "template" } : null;
  return (
    <div className={`practice drill ${review ? "with-sheet" : ""}`}>
      <div className="drill-head">
        <div>
          <span className="muted small">Luyện thêm</span>
          <h1>{d.skill?.label}</h1>
        </div>
        <Progress step={d.progress.step} k={d.progress.k} reviewing={!!review} />
      </div>
      {wanted && wanted !== d.kc && (
        <div className="note-box" role="status">
          Bạn đang có lượt luyện thêm “{d.skill?.label}” chưa xong. Làm xong lượt này rồi bấm Luyện thêm ở kỹ năng
          “{meta.kcs.find((k) => k.code === wanted)?.label ?? wanted}” để bắt đầu lượt mới.
        </div>
      )}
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
            {hint && <div className="hint-box"><b>💡 Gợi ý</b><Markdown text={hint} /></div>}
            {err && <div className="error-box">{err}</div>}
            <div className="spread">
              <Button variant="ghost" onClick={() => void askHint()} disabled={(q.hinted && !!hint) || hintBusy || busy}>
                {q.hinted && hint ? "Đã dùng gợi ý" : hintBusy ? "Đang soạn gợi ý…" : "💡 Gợi ý"}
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
        {q && <p className="muted xs">Nguồn: {q.source_label}</p>}
      </section>
      {q && !review && (
        <TechPanel title="Bài luyện thêm">
          <dl className="kv"><dt>KC</dt><dd>{q.tech.kc}</dd><dt>độ khó</dt><dd>{f2(q.tech.difficulty)}</dd><dt>mastery</dt><dd>{f2(q.tech.mastery)}</dd></dl>
          <p style={{ marginTop: 10 }}>Bài chọn bằng D-Agent: độ khó gần mức nắm vững hiện tại, ưu tiên bài chưa làm. Không thuộc chặng, không đổi lộ trình.</p>
        </TechPanel>
      )}
      {review && <FeedbackSheet review={review} explain={explain} busy={busy} onNext={() => void next()} lastLabel="Xem tổng kết" />}
    </div>
  );
}
