// Mở lượt luyện thêm 5 câu theo một điểm ngữ pháp rồi sang trang luyện (/drill). Đang có lượt khác: mở lại lượt đó.
import { useState } from "react";
import { useNavigate } from "react-router";
import { post } from "../api/client";

export function PointPracticeButton({ id, name, disabled, label = "Luyện 5 câu", className = "btn sm" }:
  { id: string; name: string; disabled?: boolean; label?: string; className?: string }) {
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  return (
    <span className="practice-btn">
      <button type="button" className={className} disabled={busy || disabled} onClick={async () => {
        setBusy(true); setErr(null);
        try {
          const r = await post<{ drill: { kc: string; point: string | null }; resumed: boolean }>(`/grammar/points/${encodeURIComponent(id)}/practice`);
          nav("/drill", { state: r.resumed && r.drill.point !== id ? { wantedLabel: name } : null });
        } catch (e) { setErr((e as Error).message); setBusy(false); }
      }}>{busy ? "Đang chọn bài…" : label}</button>
      {err && <span className="error-inline" role="alert">{err}</span>}
    </span>
  );
}
