import { useEffect, useRef } from "react";
import type { Correction, Decision } from "../api/types";
import { useTechMode } from "../state/techMode";

const OP: Record<string, string> = { R: "thay", M: "thiếu", U: "thừa" };

// Thẻ của một chỉnh sửa: gốc → đề xuất, kỹ năng, lỗi hay gợi ý, chấp nhận / bỏ qua, hỏi trợ lý.
export function CorrectionCard({ edit, onDecide, onAsk, onClose, busy }:
  { edit: Correction; onDecide: (d: Decision) => void; onAsk: () => void; onClose: () => void; busy: boolean }) {
  const [tech] = useTechMode();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { ref.current?.querySelector<HTMLButtonElement>(".corr-actions button")?.focus(); }, [edit.index]);
  const ins = !edit.orig, del = !edit.correction;
  const toggle = (d: Exclude<Decision, null>) => onDecide(edit.decision === d ? null : d);
  return (
    <div ref={ref} className={`corr-card g-${edit.group}`} role="dialog" aria-label={`Chỉnh sửa: ${edit.label}`}>
      <div className="spread">
        <span className={`pill ${edit.severity === "error" ? "red" : "gray"}`}>{edit.severity === "error" ? "Lỗi" : "Gợi ý"}</span>
        <button className="btn quiet sm" onClick={onClose} aria-label="Đóng">✕</button>
      </div>
      <div className="corr-change" lang="en">
        {ins ? <><span className="muted">thêm</span> <ins className="good">{edit.correction}</ins></>
          : del ? <><span className="muted">bỏ</span> <del className="bad">{edit.orig}</del></>
          : <><del className="bad">{edit.orig}</del> <span aria-hidden>→</span> <ins className="good">{edit.correction}</ins></>}
      </div>
      <div className="corr-skill"><span className={`dot-g g-${edit.group}`} aria-hidden />{edit.label}</div>
      <p className="muted xs">{edit.severity === "suggestion"
        ? "Đề xuất của mô hình, mô hình không chắc lắm ở loại lỗi này — hãy tự cân nhắc."
        : "Đề xuất của mô hình sửa lỗi, có thể chưa chính xác."}</p>
      <div className="row corr-actions">
        <button className={`btn sm ${edit.decision === "accept" ? "" : "ghost"}`} disabled={busy} onClick={() => toggle("accept")}
          aria-pressed={edit.decision === "accept"}>✓ Chấp nhận</button>
        <button className={`btn sm ghost ${edit.decision === "ignore" ? "on" : ""}`} disabled={busy} onClick={() => toggle("ignore")}
          aria-pressed={edit.decision === "ignore"}>Bỏ qua</button>
        <button className="btn quiet sm" onClick={onAsk}>Hỏi trợ lý</button>
      </div>
      {tech && (
        <dl className="kv corr-tech">
          <dt>ERRANT</dt><dd>{edit.type} ({OP[edit.type?.[0]] ?? "?"})</dd>
          <dt>ký tự</dt><dd>{edit.char_start}–{edit.char_end}</dd>
          <dt>KC</dt><dd>{edit.kc ?? "—"}, precision {edit.precision?.toFixed(2) ?? "—"}</dd>
        </dl>
      )}
    </div>
  );
}
