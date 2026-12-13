import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { AnimatePresence, motion } from "framer-motion";
import { ApiError, api, post } from "../api/client";
import type { ChatMsg, ChatThread } from "../api/types";
import { ChatDrillCard } from "./ChatDrillCard";
import { Markdown } from "./Markdown";
import { useTechMode } from "../state/techMode";
import { useAppData } from "../state/app";

// Câu mẫu của lõi ghi mã KC ("K7 Chọn từ"); màn hình học ẩn mã, chế độ kỹ thuật giữ nguyên.
const stripCodes = (t: string) => t.replace(/\bK\d{1,2}\s+(?=\p{L})/gu, "");

export const LLM_LABEL = "**Trợ lý giải thích thêm** _(do mô hình sinh, có thể chưa chính xác)_:";
export type ChatContext = { kind: "essay"; essayId: number } | { kind: "exercise"; step: number };

// Bong bóng trợ lý: phần sau nhãn LLM_LABEL tách thành khối riêng "do mô hình sinh".
export function AssistantText({ text: raw }: { text: string }) {
  const [tech] = useTechMode();
  const text = tech ? raw : stripCodes(raw);
  const [base, extra] = text.includes(LLM_LABEL) ? text.split(LLM_LABEL) : [text, null];
  return (
    <>
      <Markdown text={base.trim()} />
      {extra !== null && (
        <div className="llm-block">
          <div className="llm-tag">Trợ lý giải thích thêm <span>do mô hình sinh, có thể chưa chính xác</span></div>
          <Markdown text={extra.trim()} />
        </div>
      )}
    </>
  );
}

// Id tin trợ lý mang thẻ luyện mới nhất của mạch (chỉ thẻ này là khung sống).
export const liveDrillId = (msgs: ChatMsg[]) => [...msgs].reverse().find((m) => m.meta?.drill)?.id ?? null;

export function ChatBubble({ m, liveDrill }: { m: ChatMsg; liveDrill?: number | null }) {
  const sources = m.meta?.sources ?? [];
  const drill = m.meta?.drill;
  const { meta } = useAppData();
  const drillLabel = drill ? meta?.kcs.find((k) => k.code === drill.kc)?.label ?? drill.kc : "";   // tên kỹ năng, không phải mã KC
  return (
    <div className={`bubble ${m.role}`}>
      {m.role === "assistant" ? <AssistantText text={m.text} /> : m.text}
      {sources.length > 0 && (
        <div className="bubble-sources">Nguồn: {sources.map((s, i) => (
          <span key={i}>{i > 0 && "; "}{s.url ? <Link to={s.url}>{s.label}</Link> : s.label}</span>))}
        </div>
      )}
      {drill && <ChatDrillCard drillId={drill.drill_id} label={drillLabel} live={m.id === liveDrill} />}
      {m.role === "assistant" && m.source && <div className="bubble-src">{m.source === "llm" ? "Qwen" : "câu mẫu"}</div>}
    </div>
  );
}

// Ngăn trợ lý trượt từ phải. ask: câu hỏi gửi ngay khi mở (bấm chip gợi ý ở nơi khác).
export function ChatDrawer({ open, onClose, context, ask, onAsked }:
  { open: boolean; onClose: () => void; context: ChatContext; ask?: { label: string; intent: string | null; focus?: number } | null; onAsked?: () => void }) {
  const [thread, setThread] = useState<ChatThread | null>(null);
  const [tech] = useTechMode();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const endRef = useRef<HTMLDivElement>(null);
  const qs = context.kind === "essay" ? `context=essay&essay_id=${context.essayId}` : `context=exercise&step=${context.step}`;
  const body = context.kind === "essay" ? { context: "essay", essay_id: context.essayId } : { context: "exercise", step: context.step };

  const load = useCallback(async () => {
    try { setThread(await api<ChatThread>(`/chat?${qs}`)); setErr(null); } catch (e) { setErr((e as Error).message); }
  }, [qs]);
  useEffect(() => { if (open) void load(); }, [open, load]);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [thread, busy]);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const send = useCallback(async (question: string, intent: string | null, focus?: number) => {
    setBusy(true); setErr(null);
    setThread((t) => t && { ...t, messages: [...t.messages, { id: -1, role: "user", kind: "free", text: question, source: null }] });
    try {
      await post<{ messages: ChatMsg[] }>("/chat", { ...body, question, intent, ...(focus ? { focus_index: focus } : {}) });
      await load();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e));
      await load();
    } finally { setBusy(false); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [qs, load]);

  useEffect(() => {
    if (open && ask && thread) { const a = ask; onAsked?.(); void send(a.label, a.intent, a.focus); }
  }, [open, ask, thread, send, onAsked]);

  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div className="scrim" onClick={onClose} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} />
          <motion.aside className="drawer" role="dialog" aria-label="Trợ lý giải thích"
            initial={{ x: "100%" }} animate={{ x: 0 }} exit={{ x: "100%" }} transition={{ type: "tween", duration: 0.25, ease: [0.2, 0.7, 0.2, 1] }}>
            <header className="drawer-head">
              <div><b>Trợ lý giải thích</b><div className="xs" style={{ color: "#a9c6c2" }}>{thread?.mode === "llm" ? "Qwen trên máy phục vụ" : "Câu trả lời mẫu theo kỹ năng"}</div></div>
              <button className="btn quiet" style={{ color: "#fff" }} onClick={onClose} aria-label="Đóng trợ lý">✕</button>
            </header>
            <div className="drawer-body">
              {thread && thread.messages.length === 0 && <p className="muted small">Chọn một câu hỏi bên dưới để bắt đầu.</p>}
              {thread?.messages.map((m, i) => <ChatBubble key={`${m.id}-${i}`} m={m} liveDrill={liveDrillId(thread.messages)} />)}
              {busy && <div className="bubble assistant typing" aria-label="Trợ lý đang soạn"><span /><span /><span /></div>}
              {err && <div className="error-box">{err}</div>}
              <div ref={endRef} />
            </div>
            <footer className="drawer-foot">
              {thread && thread.suggestions.length > 0 && (
                <div className="chips">
                  {thread.suggestions.map((s) => <button key={s.intent} className="chip" disabled={busy} onClick={() => void send(s.label, s.intent)}>{tech ? s.label : stripCodes(s.label)}</button>)}
                </div>
              )}
              {thread?.free_allowed ? (
                <form className="ask" onSubmit={(e) => { e.preventDefault(); const t = q.trim(); if (t) { setQ(""); void send(t, null); } }}>
                  <label className="sr-only" htmlFor="ask">Câu hỏi cho trợ lý</label>
                  <input id="ask" className="input" value={q} maxLength={500} onChange={(e) => setQ(e.target.value)} placeholder="Hỏi trợ lý về bài này…" disabled={busy} />
                  <button className="btn sm" disabled={busy || !q.trim()}>Gửi</button>
                </form>
              ) : thread && <p className="muted xs">Nộp đáp án trước, rồi hỏi trợ lý về bài này.</p>}
            </footer>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}
