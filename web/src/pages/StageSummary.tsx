import { useNavigate } from "react-router";
import { useApi } from "../api/useApi";
import type { JourneyResponse, Meta } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { Loading } from "../components/States";
import { useAppData } from "../state/app";

function level(p: number, meta: Meta) {
  return meta.ui.mastery_bands.filter((b) => p >= b).length;
}

// Tổng kết chặng: số câu đúng, kỹ năng đã luyện (nấc đầu chặng → cuối chặng), mốc bài viết kiểm tra.
export function StageSummary() {
  const { meta } = useAppData();
  const nav = useNavigate();
  const { data } = useApi<JourneyResponse>("/journey");
  const st = data?.stages.at(-1);
  if (!st || !meta) return <Loading />;
  const right = st.steps.filter((s) => s.correct).length;
  const byKc = new Map<string, { label: string; before: number; after: number; n: number; ok: number }>();
  for (const s of st.steps) {
    const e = byKc.get(s.kc) ?? { label: s.label, before: s.before, after: s.after, n: 0, ok: 0 };
    e.after = s.after; e.n += 1; e.ok += s.correct ? 1 : 0;
    byKc.set(s.kc, e);
  }
  return (
    <div className="stack-lg" style={{ maxWidth: 820 }}>
      <section className="summary-hero">
        <span className="summary-medal" aria-hidden>🏁</span>
        <div>
          <h1>Xong chặng {st.index}!</h1>
          <p>Bạn làm đúng <b>{right}/{st.steps.length}</b> bài. Bước cuối: một bài viết ngắn để xem các kỹ năng vừa luyện thể hiện thế nào.</p>
        </div>
      </section>
      <Card title="Kỹ năng đã luyện trong chặng">
        <div className="stack">
          {[...byKc.entries()].map(([kc, e]) => {
            const a = level(e.before, meta), b = level(e.after, meta);
            return (
              <div key={kc} className="weak-row">
                <div><b>{e.label}</b><div className="muted xs">{e.ok}/{e.n} bài đúng</div></div>
                <div className="small">{meta.ui.mastery_labels[a]} → <b>{meta.ui.mastery_labels[b]}</b> {b > a ? <span className="delta up">▲</span> : b < a ? <span className="delta down">▼</span> : null}</div>
              </div>
            );
          })}
        </div>
      </Card>
      <div className="row"><Button variant="primary" size="lg" onClick={() => nav("/checkpoint")}>Viết bài kiểm tra</Button>
        <Button variant="ghost" onClick={() => nav("/journey")}>Xem hành trình</Button></div>
    </div>
  );
}
