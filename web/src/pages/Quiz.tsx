// Bài kiểm tra đầu vào và lượt ôn tập: chuỗi câu hỏi ngoài chặng, mỗi câu cập nhật mức nắm vững.
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { ApiError, post } from "../api/client";
import { useApi } from "../api/useApi";
import type { ChatMsg, QuizCurrent, ReviewStatus } from "../api/types";
import { isComplete, type Answer } from "../components/AnswerInput";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { FeedbackSheet } from "../components/FeedbackSheet";
import { ExerciseCard, QuizProgress } from "../components/QuizRunner";
import { ErrorState, Loading } from "../components/States";
import { TechPanel, f2 } from "../components/TechPanel";
import { useAppData } from "../state/app";
import { fixStart } from "../components/ExercisePrompt";

type Kind = "placement" | "review";
const TITLE: Record<Kind, string> = { placement: "Kiểm tra đầu vào", review: "Ôn tập hôm nay" };

function useQuiz(kind: Kind) {
  const cur = useApi<QuizCurrent>(`/${kind}/current`);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const starting = useRef(false);
  const start = useCallback(async () => {
    if (starting.current) return;                    // bấm hai lần chỉ gửi một yêu cầu
    starting.current = true; setBusy(true); setErr(null);
    try { await post(`/${kind}/start`); await cur.reload(); }
    catch (e) { setErr((e as Error).message); }
    finally { starting.current = false; setBusy(false); }
  }, [kind, cur]);
  return { cur, busy, setBusy, err, setErr, start };
}

function Runner({ kind, d, reload }: { kind: Kind; d: QuizCurrent; reload: () => Promise<void> }) {
  const { reloadMe } = useAppData();
  const [answer, setAnswer] = useState<Answer>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const submitting = useRef(false);
  const q = d.question, review = d.review;
  useEffect(() => { setAnswer(null); setErr(null); }, [q?.exercise_id]);
  const submit = async () => {
    if (!q || submitting.current || !isComplete(q.type, q.options, answer, q.prompt)) return;
    submitting.current = true; setBusy(true); setErr(null);
    try {
      await post(`/${kind}/submit`, { exercise_id: q.exercise_id, answer: q.type === "fix" ? ((answer as string) ?? fixStart(q.type, q.prompt)) : answer });
      await reload();
    } catch (e) { if (e instanceof ApiError && e.status === 409) await reload(); else setErr((e as Error).message); }
    finally { submitting.current = false; setBusy(false); }
  };
  const next = async () => {
    setBusy(true); setErr(null);
    try { await post(`/${kind}/next`); await reload(); await reloadMe(); window.scrollTo({ top: 0 }); }
    catch (e) { if (e instanceof ApiError && e.status === 409) await reload().catch(() => undefined); else setErr(e instanceof ApiError ? e.message : "Không chuyển được sang câu tiếp theo. Hãy thử lại."); }
    finally { setBusy(false); }
  };
  const explain: ChatMsg | null = review ? { id: 0, role: "assistant", kind: "explain", text: review.explain, source: "template" } : null;
  return (
    <div className={`practice drill ${review ? "with-sheet" : ""}`}>
      <div className="drill-head">
        <div><span className="muted small">{kind === "placement" ? "Bài kiểm tra ngắn" : "Ôn tập"}</span><h1>{TITLE[kind]}</h1></div>
        <QuizProgress step={d.progress.step} k={d.progress.k} reviewing={!!review} label="Câu" />
      </div>
      <ExerciseCard question={q} review={review} answer={answer} onAnswer={setAnswer} onSubmit={() => void submit()} busy={busy} err={err}
        badge={q?.own ? <span className="own-badge small">Từ bài viết của bạn</span> : undefined} />
      {q && !review && (
        <TechPanel title={TITLE[kind]}>
          <dl className="kv"><dt>KC</dt><dd>{q.tech.kc}</dd><dt>độ khó</dt><dd>{f2(q.tech.difficulty)}</dd><dt>mastery</dt><dd>{f2(q.tech.mastery)}</dd>
            {q.tech.ladder != null && <><dt>thang</dt><dd>{f2(q.tech.ladder)}</dd></>}</dl>
          <p style={{ marginTop: 10 }}>{kind === "placement"
            ? "Mỗi kỹ năng ít nhất một câu; đúng thì câu sau khó hơn, sai thì dễ hơn. Mỗi câu cập nhật mức nắm vững bằng BKT."
            : "Kỹ năng đến hạn theo hộp Leitner. Đúng hết thì lần ôn sau xa hơn, sai thì ôn lại vào ngày mai."}</p>
        </TechPanel>
      )}
      {review && <FeedbackSheet review={review} explain={explain} busy={busy} onNext={() => void next()} lastLabel="Xem kết quả" />}
    </div>
  );
}

const pct = (p: number) => `${Math.round(p * 100)}%`;

export function Placement() {
  const nav = useNavigate();
  const { me, reloadMe } = useAppData();
  const { cur, busy, err, setErr, start } = useQuiz("placement");
  const d = cur.data;
  if (cur.error) return <ErrorState message={cur.error.message} />;
  if (!d || !me) return <Loading />;
  if (d.mode === "question" || d.mode === "review") return <Runner kind="placement" d={d} reload={cur.reload} />;
  if (d.mode === "done" && d.summary) {
    const s = d.summary;
    return (
      <div className="stack-lg">
        <div className="page-head"><h1>Kết quả kiểm tra đầu vào</h1><p>Bạn làm đúng {s.correct}/{s.n} câu. Kết quả đã được tính vào mức nắm vững từng kỹ năng.</p></div>
        <div className="grid-2" style={{ alignItems: "start" }}>
          <Card title="Cấp ngữ pháp ước lượng">
            {s.level ? <p className="hero-num">{s.level.low === s.level.high ? s.level.low : `${s.level.low}–${s.level.high}`}</p> : <p className="muted">Chưa có.</p>}
            <p className="muted small">Ước lượng thô từ {s.n} câu, chỉ để chọn bài vừa sức. Cấp viết lấy từ bài viết của bạn.</p>
          </Card>
          <Card title="Kỹ năng thay đổi nhiều nhất">
            <ul className="plain-list">{(s.changed ?? []).map((c) => (
              <li key={c.kc} className="spread"><span>{c.label}</span><span className="num">{pct(c.before)} → {pct(c.after)}</span></li>))}</ul>
          </Card>
        </div>
        <div className="row"><Button variant="primary" onClick={() => nav("/journey")}>Bắt đầu chặng</Button><Button variant="ghost" onClick={() => nav("/home")}>Về trang chủ</Button></div>
      </div>
    );
  }
  if (me.essay_count === 0) {
    return <div className="stack-lg"><div className="page-head"><h1>Kiểm tra đầu vào</h1></div><p>Hãy <Link to="/onboarding/write">viết bài đầu tiên</Link> trước, rồi quay lại làm bài kiểm tra.</p></div>;
  }
  const later = async () => {
    setErr(null);
    try { await post("/placement/skip"); await reloadMe(); nav("/home"); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="stack-lg">
      <div className="page-head"><h1>Kiểm tra đầu vào</h1>
        <p>16 câu ngắn về ngữ pháp và cách viết, khoảng 10 phút. Mỗi kỹ năng ít nhất một câu; trả lời đúng thì câu sau khó hơn.
          Kết quả cập nhật mức nắm vững từng kỹ năng, để chặng đầu chọn đúng chỗ bạn cần luyện.</p></div>
      {err && <div className="error-box">{err}</div>}
      <div className="row">
        <Button variant="primary" size="lg" onClick={() => void start()} disabled={busy}>{busy ? "Đang chọn câu…" : "Bắt đầu"}</Button>
        <Button variant="ghost" onClick={() => void later()} disabled={busy}>Để sau</Button>
      </div>
    </div>
  );
}

export function Review() {
  const nav = useNavigate();
  const { cur, busy, err, start } = useQuiz("review");
  const status = useApi<ReviewStatus>("/review/status");
  const d = cur.data;
  useEffect(() => { if (d?.mode === "done") void status.reload(); }, [d?.mode]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (cur.error) return <ErrorState message={cur.error.message} />;
  if (!d || !status.data) return <Loading />;
  if (d.mode === "question" || d.mode === "review") return <Runner kind="review" d={d} reload={cur.reload} />;
  const due = status.data.due;
  const s = d.mode === "done" ? d.summary : null;
  return (
    <div className="stack-lg">
      <div className="page-head"><h1>Ôn tập hôm nay</h1>
        <p>Kỹ năng bạn đã vững được nhắc ôn sau 1, 3, 7, 14 rồi 30 ngày. Làm đúng thì lần sau xa hơn; sai thì ôn lại vào ngày mai.</p></div>
      {s && s.results && (
        <Card title="Lượt ôn gần nhất">
          <ul className="plain-list">{s.results.map((r) => <li key={r.kc} className="spread"><span>{r.label}</span><span className="num">{r.correct}/{r.n} đúng</span></li>)}</ul>
        </Card>
      )}
      {err && <div className="error-box">{err}</div>}
      {due.length > 0 ? (
        <Card title={`${due.length} kỹ năng đến hạn`}>
          <p>{due.map((x) => x.label).join(", ")}</p>
          <Button variant="primary" onClick={() => void start()} disabled={busy}>{busy ? "Đang chọn câu…" : "Bắt đầu ôn"}</Button>
        </Card>
      ) : (
        <p className="muted">Hôm nay không có kỹ năng nào cần ôn.{status.data.next_on && ` Lần ôn gần nhất: ${new Date(status.data.next_on).toLocaleDateString("vi-VN")}.`}</p>
      )}
      <div className="row"><Button variant="ghost" onClick={() => nav("/home")}>Về trang chủ</Button></div>
    </div>
  );
}
