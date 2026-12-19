import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, api, post } from "../api/client";
import type { Correction, Corrections, Decision, EssayResult } from "../api/types";
import { CorrectionCard, type Explanation } from "./CorrectionCard";
import { CorrectedText } from "./CorrectedText";

type Seg = { kind: "text"; text: string } | { kind: "edit"; edit: Correction };

// Dựng các đoạn văn bản: chữ thường xen các chỉnh sửa (sắp theo vị trí, bỏ chỉnh sửa chồng lấn).
// Dùng js_start/js_end (đơn vị UTF-16 như String.slice); char_start của server đếm theo ký tự Unicode — lệch khi có emoji.
function segments(text: string, edits: Correction[]): Seg[] {
  const out: Seg[] = [];
  let pos = 0;
  for (const e of [...edits].sort((a, b) => a.js_start - b.js_start || a.js_end - b.js_end)) {
    if (e.js_start < pos || text.slice(e.js_start, e.js_end) !== e.orig) continue;   // không bao giờ tô lệch
    if (e.js_start > pos) out.push({ kind: "text", text: text.slice(pos, e.js_start) });
    out.push({ kind: "edit", edit: e });
    pos = e.js_end;
  }
  if (pos < text.length) out.push({ kind: "text", text: text.slice(pos) });
  return out;
}

function Mark({ e, num, active, onOpen }: { e: Correction; num: number; active: boolean; onOpen: (el: HTMLElement) => void }) {
  const ref = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (!active && ref.current?.dataset.wasActive === "1") { ref.current.focus(); ref.current.dataset.wasActive = ""; }
    if (active && ref.current) ref.current.dataset.wasActive = "1"; }, [active]);
  const cls = `mk g-${e.group} ${e.severity} ${e.decision ?? "open"} ${active ? "active" : ""} ${e.orig ? "" : "ins"}`;
  const what = e.orig ? (e.correction ? `“${e.orig}” → “${e.correction}”` : `bỏ “${e.orig}”`) : `thêm “${e.correction}”`;
  const body = e.decision === "accept"
    ? (e.correction ? <ins className="good">{e.correction}{!e.orig && !/^[,.;:!?)'’"-]/.test(e.correction) ? " " : ""}</ins>
      : <del className="faded">{e.orig}</del>)
    : (e.orig || <span aria-hidden>‸</span>);
  return (
    <button type="button" ref={ref} className={cls} onClick={(ev) => onOpen(ev.currentTarget)}
      aria-label={`${e.severity === "error" ? "Lỗi" : "Gợi ý"} số ${num}, ${e.label}: ${what}${e.decision ? (e.decision === "accept" ? ", đã chấp nhận" : ", đã bỏ qua") : ""}`}>
      {body}<sup className="mk-num" aria-hidden>{num}</sup>
    </button>
  );
}

// Bài viết có tô lỗi từng chữ: bấm lỗi để xem đề xuất, chấp nhận / bỏ qua; áp dụng tất cả; bản đã sửa.
export function EssayHighlighter({ essay, onAsk }: { essay: EssayResult; onAsk: (q: { label: string; intent: string | null; focus?: number }) => void }) {
  const [corr, setCorr] = useState<Corrections>(essay.corrections!);
  const [open, setOpen] = useState<{ index: number; top: number; left: number } | null>(null);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [text, setText] = useState(essay.text);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [explained, setExplained] = useState<Record<number, Explanation>>({});
  const [explaining, setExplaining] = useState<number | null>(null);
  const [explainErr, setExplainErr] = useState<{ index: number; msg: string } | null>(null);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => { setCorr(essay.corrections!); setOpen(null); setExplained({}); }, [essay]);
  useEffect(() => {
    api<{ text: string }>(`/essays/${essay.id}/corrected?mode=accepted`).then((d) => setText(d.text)).catch(() => {});
  }, [essay.id]);
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => { if (ev.key === "Escape") setOpen(null); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const shown = corr.edits.filter((e) => !hidden.has(e.group));
  // Số thứ tự trên màn hình = vị trí trong corrections.edits (đủ cả lỗi bị lọc), khớp số trợ lý hiểu ("lỗi thứ hai").
  const numOf = (e: Correction) => corr.edits.findIndex((x) => x.index === e.index) + 1;
  const segs = useMemo(() => segments(essay.text, shown), [essay.text, shown]);
  const counts = corr.groups.map((g) => ({ ...g, n: corr.edits.filter((e) => e.group === g.key).length })).filter((g) => g.n > 0);
  const decided = corr.edits.filter((e) => e.decision).length;
  const accepted = corr.edits.filter((e) => e.decision === "accept").length;
  const current = open ? corr.edits.find((e) => e.index === open.index) ?? null : null;

  const apply = (map: Record<string, string>) =>
    setCorr((c) => ({ ...c, edits: c.edits.map((e) => ({ ...e, decision: (map[String(e.index)] as Decision) ?? null })) }));

  const send = async (items: { index: number; decision: Decision }[], source: "single" | "bulk") => {
    const before = corr;
    setCorr((c) => ({ ...c, edits: c.edits.map((e) => {
      const it = items.find((i) => i.index === e.index);
      return it && !(source === "bulk" && e.decision) ? { ...e, decision: it.decision } : e;
    }) }));
    setBusy(true); setErr(null);
    try {
      const r = await api<{ decisions: Record<string, string>; corrected_text: string }>(`/essays/${essay.id}/decisions`,
        { method: "PUT", body: JSON.stringify({ decisions: items, source }) });
      apply(r.decisions); setText(r.corrected_text);
    } catch (e) {
      setCorr(before); setErr(e instanceof ApiError ? e.message : String(e));
    } finally { setBusy(false); }
  };
  const reset = async () => {
    setBusy(true); setErr(null);
    try { await post(`/essays/${essay.id}/decisions/reset`); apply({}); setText(essay.text); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const openAt = (index: number, el: HTMLElement) => {
    const box = boxRef.current!.getBoundingClientRect(), r = el.getBoundingClientRect();
    setOpen({ index, top: r.bottom - box.top + 8, left: Math.min(Math.max(0, r.left - box.left - 20), box.width - 320) });
  };
  const explain = async (index: number) => {
    setExplaining(index); setExplainErr(null);
    try {
      const r = await post<Explanation>(`/essays/${essay.id}/explain`, { index });
      setExplained((m) => ({ ...m, [index]: r }));
    } catch (e) { setExplainErr({ index, msg: (e as Error).message }); }
    finally { setExplaining(null); }
  };
  const errorsLeft = corr.edits.filter((e) => e.severity === "error" && !e.decision);

  return (
    <div className="stack">
      <div className="hl-toolbar">
        <div className="hl-legend" role="group" aria-label="Lọc theo nhóm lỗi">
          {counts.map((g) => (
            <button key={g.key} className={`hl-chip g-${g.key} ${hidden.has(g.key) ? "off" : ""}`} aria-pressed={!hidden.has(g.key)}
              onClick={() => setHidden((h) => { const n = new Set(h); if (n.has(g.key)) n.delete(g.key); else n.add(g.key); return n; })}>
              <span className={`dot-g g-${g.key}`} aria-hidden />{g.label} <b>{g.n}</b>
            </button>
          ))}
        </div>
        <div className="row">
          <span className="small muted num">{corr.summary.errors} lỗi, {corr.summary.suggestions} gợi ý, đã xử lý {decided}/{corr.edits.length}</span>
          <button className="btn sm" disabled={busy || errorsLeft.length === 0}
            onClick={() => void send(errorsLeft.map((e) => ({ index: e.index, decision: "accept" as const })), "bulk")}>Áp dụng tất cả lỗi</button>
          <button className="btn sm ghost" disabled={busy || decided === 0} onClick={() => void reset()}>Đặt lại</button>
        </div>
      </div>
      {err && <div className="error-box" role="alert">{err}</div>}
      <div className="hl-box" ref={boxRef} onClick={(ev) => { if (ev.target === ev.currentTarget) setOpen(null); }}>
        <p className="hl-text" lang="en">
          {segs.map((s, i) => s.kind === "text" ? <Fragment key={i}>{s.text}</Fragment>
            : <Mark key={i} e={s.edit} num={numOf(s.edit)} active={open?.index === s.edit.index} onOpen={(el) => openAt(s.edit.index, el)} />)}
        </p>
        {current && open && (
          <div className="corr-pop" style={{ top: open.top, left: open.left }}>
            <CorrectionCard edit={current} num={numOf(current)} busy={busy} onClose={() => setOpen(null)}
              explanation={explained[current.index] ?? null} explaining={explaining === current.index}
              explainError={explainErr?.index === current.index ? explainErr.msg : null}
              onExplain={() => void explain(current.index)}
              onDecide={(d) => void send([{ index: current.index, decision: d }], "single")}
              onAsk={() => onAsk({ label: current.orig && current.correction
                ? `Vì sao “${current.orig}” nên sửa thành “${current.correction}”?`
                : current.orig ? `Vì sao nên bỏ “${current.orig}”?` : `Vì sao cần thêm “${current.correction}”?`, intent: null,
                focus: numOf(current) })} />
          </div>
        )}
      </div>
      <p className="muted xs">Gạch chân liền: lỗi. Gạch chân chấm: gợi ý (mô hình chưa chắc). Đề xuất do mô hình sinh, có thể chưa chính xác.</p>
      <CorrectedText essayId={essay.id} text={text} accepted={accepted} />
    </div>
  );
}
