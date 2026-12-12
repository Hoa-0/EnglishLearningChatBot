import { useState } from "react";
import { useNavigate } from "react-router";
import { post } from "../api/client";

// Mở lượt luyện thêm 5 bài cho một kỹ năng rồi sang trang luyện thêm. Đang có lượt chưa xong thì server trả lượt đó.
export function PracticeButton({ kc, label = "Luyện thêm", className = "btn sm ghost" }: { kc: string; label?: string; className?: string }) {
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  return (
    <span className="practice-btn">
      <button type="button" className={className} disabled={busy} onClick={async () => {
        setBusy(true); setErr(null);
        try {
          const r = await post<{ drill: { kc: string }; resumed: boolean }>("/drills", { kc });
          nav("/drill", { state: r.resumed && r.drill.kc !== kc ? { wanted: kc } : null });
        }
        catch (e) { setErr((e as Error).message); setBusy(false); }
      }}>{busy ? "Đang chọn bài…" : label}</button>
      {err && <span className="error-inline" role="alert">{err}</span>}
    </span>
  );
}
