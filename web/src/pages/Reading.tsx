// Đọc hiểu: chọn cấp → danh sách bài có câu hỏi → đọc bài (từ khó tô màu, bấm xem nghĩa), trả lời, nộp, xem kết quả.
import { Fragment, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { post } from "../api/client";
import { useApi } from "../api/useApi";
import type { HardWord, ReadingItem, ReadingLevel, ReadingPassageData, ReadingResult } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { Pill } from "../components/Pill";
import { ErrorState, Loading } from "../components/States";

const pct = (p: number) => `${Math.round(p * 100)}%`;

export function Reading() {
  const levels = useApi<{ default: string; levels: ReadingLevel[] }>("/reading/levels");
  const [level, setLevel] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const cur = level ?? levels.data?.default ?? null;
  const list = useApi<{ items: ReadingItem[]; total: number; page: number; page_size: number }>(cur ? `/reading/passages?level=${cur}&page=${page}` : null);
  if (levels.error) return <ErrorState message={levels.error.message} />;
  if (!levels.data) return <Loading />;
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / list.data.page_size)) : 1;
  return (
    <div className="stack-lg">
      <div className="page-head"><h1>Đọc hiểu</h1>
        <p>Bài đọc theo cấp (OneStopEnglish), mỗi bài vài câu hỏi về ý chính, chi tiết, nghĩa của từ và suy luận. Từ khó được tô màu, bấm vào để xem nghĩa.</p></div>
      <div className="level-tabs" role="tablist" aria-label="Cấp">
        {levels.data.levels.map((lv) => (
          <button key={lv.level} role="tab" aria-selected={lv.level === cur} className={`level-tab ${lv.level === cur ? "active" : ""}`}
            onClick={() => { setLevel(lv.level); setPage(1); }}>
            <b>{lv.level}</b><span className="muted xs">đã đọc {lv.read}/{lv.passages} bài</span>
          </button>
        ))}
      </div>
      {list.error ? <ErrorState message={list.error.message} /> : !list.data ? <Loading /> : list.data.total === 0 ? (
        <Card><p className="muted">Cấp này chưa có bài nào có câu hỏi. Câu hỏi đang được sinh và kiểm tra dần.</p></Card>
      ) : (
        <>
          <ul className="reading-list">
            {list.data.items.map((r) => (
              <li key={r.id}>
                <Link to={`/reading/${encodeURIComponent(r.id)}`} className="reading-item">
                  <b>{r.title}</b>
                  <span className="muted small">{r.words} từ · {r.n_questions} câu hỏi{r.last ? ` · lần gần nhất đúng ${r.last.correct}/${r.last.n}` : ""}</span>
                </Link>
              </li>
            ))}
          </ul>
          {pages > 1 && (
            <div className="row">
              <Button variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Trang trước</Button>
              <span className="muted small">Trang {page}/{pages}</span>
              <Button variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Trang sau</Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}

// Tô từ khó trong bài: tách theo từ, khớp dạng từ (không phân biệt hoa thường).
function Passage({ text, hard, onPick }: { text: string; hard: HardWord[]; onPick: (w: HardWord) => void }) {
  const byForm = useMemo(() => new Map(hard.map((w) => [w.form.toLowerCase(), w])), [hard]);
  return (
    <div className="reading-text" lang="en">
      {text.split("\n").filter((p) => p.trim()).map((p, i) => (
        <p key={i}>{p.split(/(\b[A-Za-z]+(?:'[a-z]+)?\b)/).map((tok, j) => {
          const w = byForm.get(tok.toLowerCase());
          return w ? <button key={j} type="button" className="hard-word" onClick={() => onPick(w)}>{tok}</button> : <Fragment key={j}>{tok}</Fragment>;
        })}</p>
      ))}
    </div>
  );
}

export function ReadingPassage() {
  const { id = "" } = useParams();
  const d = useApi<ReadingPassageData>(`/reading/passages/${encodeURIComponent(id)}`);
  const [answers, setAnswers] = useState<Record<number, number>>({});
  const [result, setResult] = useState<ReadingResult | null>(null);
  const [picked, setPicked] = useState<HardWord | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const sending = useRef(false);
  if (d.error) return <ErrorState message={d.error.status === 404 ? "Bài đọc này chưa có câu hỏi." : d.error.message}
    action={<Link className="btn ghost sm" to="/reading">Về danh sách bài đọc</Link>} />;
  if (!d.data) return <Loading />;
  const p = d.data;
  const all = p.questions.every((q) => answers[q.id] !== undefined);
  const res = new Map(result?.results.map((r) => [r.question_id, r]) ?? []);
  const send = async () => {
    if (sending.current || !all) return;
    sending.current = true; setBusy(true); setErr(null);
    try {
      setResult(await post<ReadingResult>(`/reading/passages/${encodeURIComponent(p.id)}/submit`,
        { answers: Object.fromEntries(Object.entries(answers).map(([k, v]) => [k, v])) }));
      window.scrollTo({ top: 0 });
    } catch (e) { setErr((e as Error).message); } finally { sending.current = false; setBusy(false); }
  };
  const again = () => { setAnswers({}); setResult(null); };
  return (
    <div className="stack-lg">
      <div className="page-head">
        <Link to="/reading" className="small">← Đọc hiểu</Link>
        <h1 lang="en">{p.title}</h1>
        <div className="row"><Pill tone="gray">Cấp {p.cefr}</Pill><span className="muted xs">Nguồn: {p.source} ({p.license})</span></div>
      </div>
      {result && (
        <Card title={`Kết quả: đúng ${result.correct}/${result.n} câu`}>
          <ul className="plain-list">{result.skills.map((s) => (
            <li key={s.skill} className="spread"><span>{s.label}</span><span className="num">{pct(s.before)} → {pct(s.after)} ({s.level_after.label})</span></li>))}</ul>
          <div className="row" style={{ marginTop: 10 }}><Button variant="ghost" onClick={again}>Làm lại bài này</Button><Link className="btn sm" to="/reading">Bài khác</Link></div>
        </Card>
      )}
      <div className="reading-layout">
        <Card title="Bài đọc">
          <Passage text={p.text} hard={p.hard_words} onPick={setPicked} />
        </Card>
        {p.hard_words.length > 0 && (
          <Card title="Từ khó" className="reading-words">
            {picked && (
              <div className="note-box" role="status">
                <b lang="en">{picked.word}</b> ({picked.cefr}): {picked.meaning.vi ?? <span lang="en">{picked.meaning.en}</span>}
                {picked.meaning.vi && picked.meaning.vi_label && <span className="kb-machine"> ({picked.meaning.vi_label})</span>}
              </div>
            )}
            <ul className="plain-list">{p.hard_words.map((w) => (
              <li key={w.word}><Link to={`/vocab/${encodeURIComponent(w.word)}`} lang="en">{w.word}</Link> <span className="muted xs">{w.cefr}</span>
                <div className="muted small">{w.meaning.vi ?? <span lang="en">{w.meaning.en}</span>}</div></li>))}</ul>
          </Card>
        )}
      </div>
      <Card title="Câu hỏi">
        <p className="muted xs">{p.label}</p>
        <ol className="reading-questions">
          {p.questions.map((q) => {
            const r = res.get(q.id);
            return (
              <li key={q.id}>
                <p><span className="muted xs">{q.kind_label}</span><br /><span lang="en">{q.question}</span></p>
                <div className="options mcq4" role="radiogroup" aria-label={q.question}>
                  {q.options.map((o, i) => {
                    const cls = r ? (i === r.key ? "is-key" : i === r.answer ? "picked" : "") : answers[q.id] === i ? "picked" : "";
                    return (
                      <button key={i} type="button" role="radio" aria-checked={answers[q.id] === i} disabled={!!result || busy}
                        className={`option ${cls}`} onClick={() => setAnswers((a) => ({ ...a, [q.id]: i }))}>
                        <span className="option-key" aria-hidden>{String.fromCharCode(65 + i)}</span><span lang="en">{o}</span>
                      </button>
                    );
                  })}
                </div>
                {r && (
                  <p className={`small ${r.correct ? "ok-text" : "bad-text"}`}>{r.correct ? "Đúng." : "Chưa đúng."}
                    {r.evidence && <> Trong bài: <q lang="en">{r.evidence}</q></>}</p>
                )}
              </li>
            );
          })}
        </ol>
        {err && <div className="error-box">{err}</div>}
        {!result && <Button variant="primary" onClick={() => void send()} disabled={!all || busy}>{busy ? "Đang chấm…" : "Nộp bài"}</Button>}
      </Card>
    </div>
  );
}
