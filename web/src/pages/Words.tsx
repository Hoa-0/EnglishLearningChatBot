// Học từ vựng: chọn cấp → nhóm 20 từ (theo thứ hạng NGSL) → học thẻ hoặc làm một lượt 10 câu.
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ApiError, api, post } from "../api/client";
import { useApi } from "../api/useApi";
import type { WordCardData, WordGroupDetail, WordGroupRow, WordLevel, WordSessionState } from "../api/types";
import type { Answer } from "../components/AnswerInput";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { QuizProgress } from "../components/QuizRunner";
import { ErrorState, Loading } from "../components/States";
import { CardDeck, posVi } from "../components/WordCard";
import { WordQuestion } from "../components/WordQuestion";
import { useAppData } from "../state/app";

const pct = (p: number) => `${Math.round(p * 100)}%`;

export function Words() {
  const { me } = useAppData();
  const levels = useApi<{ default: string; levels: WordLevel[] }>("/words/levels");
  const [level, setLevel] = useState<string | null>(null);
  const cur = level ?? levels.data?.default ?? null;
  const groups = useApi<WordGroupRow[]>(cur ? `/words/groups?level=${cur}` : null);
  if (levels.error) return <ErrorState message={levels.error.message} />;
  if (!levels.data) return <Loading />;
  return (
    <div className="stack-lg">
      <div className="page-head"><h1>Học từ vựng</h1>
        <p>Từ thông dụng (NGSL) chia theo cấp, mỗi nhóm 20 từ. Học thẻ để làm quen, rồi làm bài chọn nghĩa và điền từ để biết bạn đã nắm nhóm đến đâu.</p></div>
      {me && me.words_due > 0 && (
        <Card title="Ôn từ hôm nay" aside={<Link to="/words/review" className="small">Bắt đầu</Link>}>
          <p>{me.words_due} từ đến hạn ôn.</p>
        </Card>
      )}
      <div className="level-tabs" role="tablist" aria-label="Cấp">
        {levels.data.levels.map((lv) => (
          <button key={lv.level} role="tab" aria-selected={lv.level === cur} className={`level-tab ${lv.level === cur ? "active" : ""}`}
            onClick={() => setLevel(lv.level)}>
            <b>{lv.level}</b><span className="muted xs">{lv.mastered}/{lv.groups} nhóm vững</span>
          </button>
        ))}
      </div>
      {groups.error ? <ErrorState message={groups.error.message} /> : !groups.data ? <Loading /> : (
        <div className="word-groups">
          {groups.data.map((g) => (
            <Link key={g.id} to={`/words/${g.id}`} className={`word-group ${g.mastered ? "mastered" : ""}`}>
              <span className="word-group-title">{g.label}</span>
              <span className="meter" aria-hidden><span style={{ width: pct(g.mastery ?? 0) }} /></span>
              <span className="muted xs">{g.mastery == null ? "Chưa làm bài" : g.mastered ? "Đã vững" : `${pct(g.mastery)} · đúng ${g.correct_words}/${g.need_words} từ`}
                {g.new_words > 0 ? ` · ${g.new_words} từ mới` : ""}</span>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

function SessionRunner({ d, setD, onExit }: { d: WordSessionState; setD: (s: WordSessionState) => void; onExit: () => void }) {
  const { reloadMe } = useAppData();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const sending = useRef(false);
  const call = async (path: string, body?: unknown) => {
    if (sending.current) return;
    sending.current = true; setBusy(true); setErr(null);
    try { setD(await post<WordSessionState>(path, body)); window.scrollTo({ top: 0 }); }
    catch (e) { setErr(e instanceof ApiError && e.status === 404 ? "Lượt học này đã kết thúc hoặc đã được mở lại ở nơi khác." : (e as Error).message); }
    finally { sending.current = false; setBusy(false); }
  };
  if (d.mode === "done" && d.summary) {
    const s = d.summary;
    return (
      <Card title={`Kết quả: ${d.group?.label ?? ""}`}>
        <p>Bạn làm đúng {s.correct}/{s.n} câu. Mức nắm vững nhóm: {s.before != null ? pct(s.before) : "—"} → {s.after != null ? pct(s.after) : "—"}
          {s.level_after ? ` (${s.level_after.label})` : ""}.</p>
        {s.mastered ? <p>Bạn đã vững nhóm này.</p>
          : s.correct_words != null && s.need_words != null && <p className="muted small">Đã làm đúng {s.correct_words}/{s.need_words} từ khác nhau trong nhóm; nhóm được tính là vững khi đủ {s.need_words} từ và mức nắm vững đạt 75%.</p>}
        <div className="row"><Button variant="primary" onClick={() => { void reloadMe(); onExit(); }}>Về nhóm từ</Button></div>
      </Card>
    );
  }
  return (
    <div className="practice drill">
      <div className="drill-head">
        <div><span className="muted small">Làm bài</span><h1>{d.group?.label}</h1></div>
        {d.progress && <QuizProgress step={d.progress.step} k={d.progress.k} reviewing={d.mode === "review"} label="Câu" />}
      </div>
      <WordQuestion question={d.question} review={d.review} busy={busy} err={err}
        onSubmit={(a: Answer) => void call(`/words/sessions/${d.session_id}/submit`, { answer: a })}
        onNext={() => void call(`/words/sessions/${d.session_id}/next`)} />
    </div>
  );
}

export function WordGroup() {
  const { group = "" } = useParams();
  const nav = useNavigate();
  const detail = useApi<WordGroupDetail>(`/words/groups/${group}`);
  const current = useApi<WordSessionState>("/words/sessions/current");
  const [mode, setMode] = useState<"list" | "cards" | "session">("list");
  const [deck, setDeck] = useState<WordCardData[] | null>(null);
  const [session, setSession] = useState<WordSessionState | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {                                   // lượt học đang dở của nhóm này → mở lại
    const c = current.data;
    if (c && c.mode !== "none" && c.group?.id === group && mode === "list" && !session) { setSession(c); setMode("session"); }
  }, [current.data]);                                 // eslint-disable-line react-hooks/exhaustive-deps
  if (detail.error) return <ErrorState message={detail.error.status === 404 ? "Không có nhóm từ này." : detail.error.message} />;
  if (!detail.data) return <Loading />;
  const g = detail.data;
  const back = async () => { setMode("list"); setSession(null); setDeck(null); await detail.reload(); await current.reload(); };
  if (mode === "session" && session) return <SessionRunner d={session} setD={setSession} onExit={() => void back()} />;
  const newCount = g.words.filter((w) => w.box == null).length;
  const openCards = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await fetchCards(group);
      setDeck(r); setMode("cards");
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const startSession = async () => {
    setBusy(true); setErr(null);
    try { setSession(await post<WordSessionState>("/words/sessions", { group })); setMode("session"); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="stack-lg">
      <div className="page-head">
        <Link to="/words" className="small">← Các nhóm từ</Link>
        <h1>{g.label}</h1>
        <p>{g.mastery == null ? "Chưa làm bài nhóm này." : `Mức nắm vững: ${pct(g.mastery)} (${g.level_label?.label ?? ""})${g.mastered ? " — đã vững." : "."}`}
          {!g.mastered && ` Đã làm đúng ${g.correct_words}/${g.need_words} từ khác nhau; cần đủ ${g.need_words} từ để tính là vững.`}</p>
      </div>
      {mode === "cards" && deck ? (
        <CardDeck cards={deck} doneText="Đã học xong thẻ mới của nhóm; các từ này sẽ được nhắc ôn từ ngày mai." onDone={() => void back()} />
      ) : (
        <>
          {err && <div className="error-box">{err}</div>}
          <div className="row">
            <Button variant="primary" onClick={() => void openCards()} disabled={busy || newCount === 0}>{newCount > 0 ? `Học thẻ (${newCount} từ mới)` : "Đã học hết thẻ"}</Button>
            <Button onClick={() => void startSession()} disabled={busy}>Làm bài (10 câu)</Button>
            <Button variant="ghost" onClick={() => nav("/words/review")}>Ôn thẻ đến hạn</Button>
          </div>
          <Card title={`${g.words.length} từ trong nhóm`}>
            <table className="compare word-table">
              <thead><tr><th>Từ</th><th>Nghĩa</th><th>Thẻ</th></tr></thead>
              <tbody>{g.words.map((w) => (
                <tr key={w.word}>
                  <td><Link to={`/vocab/${encodeURIComponent(w.word)}`} lang="en">{w.word}</Link><div className="muted xs">{posVi(w.pos)}</div></td>
                  <td>{w.meaning.vi ?? <span lang="en">{w.meaning.en}</span>}{w.meaning.vi && w.meaning.vi_label && <span className="kb-machine"> ({w.meaning.vi_label})</span>}</td>
                  <td className="num">{w.box == null ? "—" : `hộp ${w.box}`}</td>
                </tr>))}</tbody>
            </table>
          </Card>
        </>
      )}
    </div>
  );
}

async function fetchCards(group: string): Promise<WordCardData[]> {
  return (await api<{ cards: WordCardData[] }>(`/words/cards/new?group=${encodeURIComponent(group)}`)).cards;
}
