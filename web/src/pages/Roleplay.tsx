import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ApiError, api, post } from "../api/client";
import type { RoleplayHome, RoleplaySession, RoleplaySituation, RoleplaySummary, RoleplayTurn } from "../api/types";
import { Markdown } from "../components/Markdown";
import { ErrorState, Loading } from "../components/States";

const LEVELS = ["A2", "B1", "B2"] as const;
const when = (s: string) => new Date(s.replace(" ", "T") + "Z").toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" });

// Thực hành hội thoại đóng vai: /talk chọn tình huống, /talk/:sessionId là một phiên (tải lại vẫn đúng phiên).
export function Roleplay() {
  const { sessionId } = useParams();
  return sessionId ? <RoleplayChat sid={sessionId} /> : <RoleplayPicker />;
}

function RoleplayPicker() {
  const nav = useNavigate();
  const [home, setHome] = useState<RoleplayHome | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  useEffect(() => { api<RoleplayHome>("/roleplay/situations").then(setHome, (e) => setErr((e as Error).message)); }, []);

  const start = async (s: RoleplaySituation) => {
    setBusy(s.id); setErr(null);
    try {
      const r = await post<{ session: RoleplaySession }>("/roleplay/sessions", { situation: s.id });
      nav(`/talk/${r.session.id}`);
    } catch (e) { setErr(e instanceof ApiError ? e.message : String(e)); setBusy(null); }
  };

  if (!home) return err ? <ErrorState message={err} /> : <Loading />;
  const titles = Object.fromEntries(home.situations.map((s) => [s.id, s.title_vi]));
  return (
    <div className="stack-lg">
      <div className="page-head">
        <h1>Giao tiếp</h1>
        <p>Chọn một tình huống, trợ lý đóng vai và trò chuyện với bạn bằng tiếng Anh. Lỗi hiện nhẹ bên dưới câu của bạn,
          không cắt ngang cuộc nói chuyện. Muốn hỏi nhanh (“từ này tiếng Anh là gì?”) thì gõ bằng tiếng Việt. Lỗi được
          ghi vào Sổ lỗi, không làm thay đổi mức thành thạo.</p>
      </div>
      {!home.available && <div className="error-box" role="alert">{home.message}</div>}
      {err && <div className="error-box" role="alert">{err}</div>}
      {LEVELS.map((lv) => (
        <section key={lv} className="stack">
          <h2>Trình độ {lv}</h2>
          <div className="rp-situations">
            {home.situations.filter((s) => s.cefr === lv).map((s) => (
              <div key={s.id} className="card tight rp-situation">
                <h3>{s.title_vi}</h3>
                <p className="small">{s.learner_goal_vi}</p>
                <p className="muted xs">Trợ lý đóng vai: {s.role_vi}</p>
                <button className="btn sm" disabled={!home.available || busy !== null} onClick={() => void start(s)}>
                  {busy === s.id ? "Đang mở…" : "Bắt đầu"}
                </button>
              </div>
            ))}
          </div>
        </section>
      ))}
      {home.sessions.length > 0 && (
        <section className="stack">
          <h2>Các phiên gần đây</h2>
          <ul className="plain-list">
            {home.sessions.map((s) => (
              <li key={s.id}>
                <Link to={`/talk/${s.id}`}>{s.title_vi ?? titles[s.situation] ?? s.situation}</Link>{" "}
                <span className="muted xs">{when(s.created_at)} · {s.status === "done" ? "đã kết thúc" : "đang dở"}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function Turn({ t }: { t: RoleplayTurn }) {
  if (t.role === "side") return <div className="bubble side"><Markdown text={t.text} /><div className="bubble-src">Trả lời câu hỏi phụ (Qwen)</div></div>;
  if (t.role === "bot") return <div className="bubble assistant">{t.text}</div>;
  return (
    <div className="rp-turn user">
      <div className="bubble user">{t.text}</div>
      {t.errors.length > 0 && (
        <div className="rp-errors" aria-label="Lỗi trong câu này">
          {t.errors.map((e, i) => (
            <span key={i} className="rp-error" title={`${e.sentence} → ${e.sentence_fixed}`}>
              {e.orig ? <del>{e.orig}</del> : null}{e.orig && e.correction ? " → " : ""}{e.correction ? <ins>{e.correction}</ins> : <span>(bỏ)</span>}
              {" · "}{e.kc_name}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

function Summary({ s }: { s: RoleplaySummary }) {
  return (
    <div className="card stack">
      <div className="card-title"><h2>Tóm tắt phiên</h2><span className="muted small">{s.turns} lượt · {s.total_errors} lỗi</span></div>
      {s.errors.length === 0 ? <p>Không thấy lỗi nào trong các lượt của bạn. Tốt lắm!</p> : (
        <div className="stack">
          {s.errors.map((e) => (
            <div key={e.kc}>
              <strong>{e.name}</strong> <span className="pill gray">{e.count} lỗi</span>
              <ul className="plain-list">
                {e.examples.map((x, i) => <li key={i} className="small"><del>{x.original}</del><br /><ins>{x.correction}</ins></li>)}
              </ul>
            </div>
          ))}
          <p className="small"><Link to="/mistakes">Xem trong Sổ lỗi</Link> để luyện thêm các kỹ năng này.</p>
        </div>
      )}
      <div>
        <h3>Từ vựng của tình huống</h3>
        <div className="chips rp-vocab">
          {s.vocab.map((v) => (
            <span key={v.word} className={`pill ${v.used ? "" : "gray"}`} title={v.used ? "Bạn đã dùng từ này" : "Chưa dùng trong phiên"}>
              {v.used ? "✓ " : ""}{v.word}{v.meaning ? ` — ${v.meaning}` : ""}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}

function RoleplayChat({ sid }: { sid: string }) {
  const [s, setS] = useState<RoleplaySession | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState("");
  const endRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try { setS((await api<{ session: RoleplaySession }>(`/roleplay/sessions/${sid}`)).session); setErr(null); }
    catch (e) { setErr((e as Error).message); }
  }, [sid]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [s, busy]);

  const send = async () => {
    const t = text.trim();
    if (!t || !s) return;
    setBusy(true); setErr(null);
    const pending: RoleplayTurn = { id: -1, role: "user", text: t, side: false, source: null, errors: [] };
    setS({ ...s, turns: [...s.turns, pending] });
    try {
      const r = await post<{ turns: RoleplayTurn[] }>(`/roleplay/sessions/${sid}/turns`, { text: t });
      setS((cur) => cur && { ...cur, turns: [...cur.turns.filter((x) => x.id !== -1), ...r.turns] });
      setText("");
    } catch (e) {
      setS((cur) => cur && { ...cur, turns: cur.turns.filter((x) => x.id !== -1) });
      setErr(e instanceof ApiError ? e.message : String(e));
    } finally { setBusy(false); }
  };
  const finish = async () => {
    setBusy(true); setErr(null);
    try { await post(`/roleplay/sessions/${sid}/end`); await load(); }
    catch (e) { setErr(e instanceof ApiError ? e.message : String(e)); }
    finally { setBusy(false); }
  };

  if (!s) return err ? <ErrorState message={err} /> : <Loading />;
  const sit = s.situation;
  const done = s.status === "done";
  return (
    <div className="stack-lg">
      <div className="page-head">
        <p className="small"><Link to="/talk">← Chọn tình huống khác</Link></p>
        <h1>{sit?.title_vi ?? "Hội thoại"} {sit && <span className="pill">{sit.cefr}</span>}</h1>
        {sit && <p>{sit.learner_goal_vi} <span className="muted small">Trợ lý đóng vai: {sit.role_vi}.</span></p>}
        {sit && !done && <div className="chips">{sit.vocab.map((w) => <span key={w} className="pill gray">{w}</span>)}</div>}
      </div>
      <section className="tutor-chat" aria-label="Hội thoại đóng vai">
        <div className="tutor-msgs">
          {s.turns.map((t, i) => <Turn key={`${t.id}-${i}`} t={t} />)}
          {busy && !done && <div className="bubble assistant typing" aria-label="Trợ lý đang trả lời"><span /><span /><span /></div>}
          {err && <div className="error-box" role="alert">{err}</div>}
          <div ref={endRef} />
        </div>
        {!done && (
          <div className="tutor-foot">
            <form className="ask" onSubmit={(e) => { e.preventDefault(); void send(); }}>
              <label className="sr-only" htmlFor="rp-text">Câu của bạn</label>
              <input id="rp-text" className="input" value={text} maxLength={400} onChange={(e) => setText(e.target.value)}
                placeholder="Trả lời bằng tiếng Anh… (hỏi nhanh thì gõ tiếng Việt)" disabled={busy} />
              <button className="btn sm" disabled={busy || !text.trim()}>Gửi</button>
            </form>
            <div><button className="btn sm ghost" disabled={busy} onClick={() => void finish()}>Kết thúc và xem tóm tắt</button></div>
          </div>
        )}
      </section>
      {done && s.summary && <Summary s={s.summary} />}
    </div>
  );
}
