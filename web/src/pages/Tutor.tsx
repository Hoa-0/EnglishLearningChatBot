import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ApiError, api, post } from "../api/client";
import type { ChatMsg, TutorSession, TutorThread } from "../api/types";
import { ChatBubble, liveDrillId } from "../components/ChatDrawer";
import { ErrorState, Loading } from "../components/States";

const when = (s: string) => new Date(s.replace(" ", "T") + "Z").toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" });

// Trò chuyện chung với trợ lý: nhiều phiên, phiên đang mở nằm trong URL (/tutor/:sessionId) để tải lại vẫn đúng phiên.
export function Tutor() {
  const { sessionId } = useParams();
  const nav = useNavigate();
  const [sessions, setSessions] = useState<TutorSession[] | null>(null);
  const [thread, setThread] = useState<TutorThread | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [q, setQ] = useState("");
  const endRef = useRef<HTMLDivElement>(null);

  const loadSessions = useCallback(async () => {
    const r = await api<{ sessions: TutorSession[] }>("/tutor/sessions");
    setSessions(r.sessions);
    return r.sessions;
  }, []);
  // Một lần tạo tại một thời điểm: StrictMode chạy effect hai lần, bấm "mới" liên tục cũng chỉ gửi một yêu cầu.
  // Server dùng lại phiên mới nhất nếu phiên đó chưa có tin nhắn.
  const creating = useRef<Promise<void> | null>(null);
  const create = useCallback(() => {
    creating.current ??= (async () => {
      try {
        const r = await post<{ session: TutorSession }>("/tutor/sessions");
        await loadSessions();
        nav(`/tutor/${r.session.id}`);
      } finally { creating.current = null; }
    })();
    return creating.current;
  }, [loadSessions, nav]);

  useEffect(() => {
    void (async () => {
      try {
        const list = await loadSessions();
        if (!sessionId) {
          if (list.length) nav(`/tutor/${list[0].id}`, { replace: true });
          else await create();
        }
      } catch (e) { setErr((e as Error).message); }
    })();
  }, [sessionId, loadSessions, create, nav]);

  const loadThread = useCallback(async () => {
    if (!sessionId) return;
    try { setThread(await api<TutorThread>(`/tutor/sessions/${sessionId}`)); setErr(null); }
    catch (e) { setThread(null); setErr((e as Error).message); }
  }, [sessionId]);
  useEffect(() => { void loadThread(); }, [loadThread]);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [thread, busy]);

  const send = async (question: string) => {
    if (!sessionId || !question.trim()) return;
    setBusy(true); setErr(null);
    setThread((t) => t && { ...t, messages: [...t.messages, { id: -1, role: "user", kind: "free", text: question, source: null } as ChatMsg] });
    try { await post(`/tutor/sessions/${sessionId}/messages`, { question }); }
    catch (e) { setErr(e instanceof ApiError ? e.message : String(e)); }
    finally { await loadThread(); await loadSessions(); setBusy(false); }
  };

  if (!sessions) return err ? <ErrorState message={err} /> : <Loading />;
  return (
    <div className="stack-lg">
      <div className="page-head">
        <h1>Trợ lý</h1>
        <p>Hỏi về lỗi trong bài viết gần nhất (“lỗi thứ hai sai ở đâu?”), ngữ pháp, từ vựng, hoặc xin bài luyện. Câu trả lời có căn cứ ghi nguồn bên dưới.</p>
      </div>
      <div className="tutor">
        <nav className="tutor-list" aria-label="Các cuộc trò chuyện">
          <button className="btn sm" onClick={() => { create().catch((e) => setErr((e as Error).message)); }} disabled={busy}>+ Cuộc trò chuyện mới</button>
          {sessions.map((s) => (
            <Link key={s.id} to={`/tutor/${s.id}`} className={s.id === sessionId ? "active" : ""} aria-current={s.id === sessionId ? "page" : undefined}>
              <span className="small">{s.title ?? "Cuộc trò chuyện mới"}</span>
              <span className="muted xs">{when(s.updated_at)}</span>
            </Link>
          ))}
        </nav>
        <section className="tutor-chat" aria-label="Trò chuyện với trợ lý">
          <div className="tutor-msgs">
            {thread && thread.messages.length === 0 && <p className="muted small">Bắt đầu bằng một câu hỏi, hoặc chọn gợi ý bên dưới.</p>}
            {thread?.messages.map((m, i) => <ChatBubble key={`${m.id}-${i}`} m={m} liveDrill={liveDrillId(thread.messages)} />)}
            {busy && <div className="bubble assistant typing" aria-label="Trợ lý đang soạn"><span /><span /><span /></div>}
            {err && <div className="error-box" role="alert">{err}</div>}
            <div ref={endRef} />
          </div>
          <div className="tutor-foot">
            {thread && thread.messages.length === 0 && thread.suggestions.length > 0 && (
              <div className="chips">{thread.suggestions.map((s) => <button key={s.label} className="chip" disabled={busy} onClick={() => void send(s.label)}>{s.label}</button>)}</div>
            )}
            <form className="ask" onSubmit={(e) => { e.preventDefault(); const t = q.trim(); if (t) { setQ(""); void send(t); } }}>
              <label className="sr-only" htmlFor="tutor-q">Câu hỏi cho trợ lý</label>
              <input id="tutor-q" className="input" value={q} maxLength={500} onChange={(e) => setQ(e.target.value)} placeholder="Hỏi trợ lý…" disabled={busy || !thread} />
              <button className="btn sm" disabled={busy || !q.trim() || !thread}>Gửi</button>
            </form>
            {thread && <p className="muted xs">{thread.mode === "llm" ? "Qwen trên máy phục vụ" : "Chưa kết nối máy phục vụ: trả lời bằng câu mẫu và nội dung trong kho."}</p>}
          </div>
        </section>
      </div>
    </div>
  );
}
