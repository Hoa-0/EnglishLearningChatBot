import { useState } from "react";
import { useNavigate } from "react-router";
import { post } from "../api/client";
import type { Me } from "../api/types";
import { Button } from "./Button";

// Thẻ lớn "Tiếp tục" theo giai đoạn của người học.
export function ContinueCard({ me, onChanged }: { me: Me; onChanged: () => Promise<void> }) {
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const st = me.stage;
  let title = "", sub = "", cta = "", go: () => void = () => {};
  if (me.phase === "no_essay") { title = "Viết bài đầu tiên"; sub = "Một đoạn 150–250 từ để tìm ra kỹ năng bạn nên luyện."; cta = "Viết bài"; go = () => nav("/onboarding/write"); }
  else if (me.phase === "practice" || me.phase === "reviewing") {
    title = `Chặng ${st?.index}: bài ${(st?.done_steps ?? 0) + (me.phase === "practice" ? 1 : 0)} trên ${st?.k}`;
    sub = me.phase === "reviewing" ? "Bạn đang xem kết quả bài vừa làm." : "Mỗi bài chỉ mất khoảng một phút.";
    cta = "Học tiếp"; go = () => nav("/practice");
  } else if (me.phase === "checkpoint_due") { title = `Bài viết kiểm tra chặng ${st?.index}`; sub = "Bạn đã xong các bài luyện. Viết một đoạn mới để xem mình tiến bộ ra sao."; cta = "Viết bài kiểm tra"; go = () => nav("/checkpoint"); }
  else {
    const n = (st?.index ?? 0) + 1;
    title = `Chặng ${n} đã sẵn sàng`; sub = "10 bài ngắn chọn theo bài viết mới nhất của bạn."; cta = `Bắt đầu chặng ${n}`;
    go = async () => { setBusy(true); try { await post("/journey/stages"); await onChanged(); nav("/practice"); } catch (e) { setErr((e as Error).message); setBusy(false); } };
  }
  const pct = st && me.phase !== "ready" ? Math.round((st.done_steps / st.k) * 100) : 0;
  return (
    <section className="continue">
      <div className="stack" style={{ gap: 8 }}>
        <span className="continue-kicker">Tiếp tục</span>
        <h2>{title}</h2>
        <p className="continue-sub">{sub}</p>
        {st && (me.phase === "practice" || me.phase === "reviewing") && (
          <div className="continue-bar" role="img" aria-label={`Đã làm ${st.done_steps} trên ${st.k} bài`}><i style={{ width: `${pct}%` }} /></div>
        )}
        {err && <div className="error-box">{err}</div>}
      </div>
      <Button variant="primary" size="lg" onClick={go} disabled={busy}>{busy ? "Đang chọn bài…" : cta}</Button>
    </section>
  );
}
