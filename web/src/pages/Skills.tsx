import { useApi } from "../api/useApi";
import type { SkillsResponse, TechGraph } from "../api/types";
import { Card } from "../components/Card";
import { Pill } from "../components/Pill";
import { SkillCard } from "../components/SkillCard";
import { SkillGraph } from "../components/SkillGraph";
import { ErrorState, Loading } from "../components/States";
import { TechPanel, f2 } from "../components/TechPanel";
import { useTechMode } from "../state/techMode";
import { useAppData } from "../state/app";

function TechGraphPanel() {
  const { meta } = useAppData();
  const g = useApi<TechGraph>("/tech/graph");
  return (
    <TechPanel title="Đồ thị kỹ năng (14 KC)">
      {g.data ? <SkillGraph g={g.data} meta={meta} /> : <p>Đang tải…</p>}
      <p style={{ marginTop: 8 }}>KnowLP-G chọn KC theo lợi ích kỳ vọng w_k·(1 − m_k)·learn·f_k; f_k giảm khi KC còn tiên quyết trực tiếp dưới θ_pre = 0,625.</p>
    </TechPanel>
  );
}

export function Skills() {
  const { data, error } = useApi<SkillsResponse>("/skills");
  const [tech] = useTechMode();
  if (error) return <ErrorState message={error.message} />;
  if (!data) return <Loading />;
  return (
    <div className="stack-lg">
      <div className="page-head">
        <h1>Kỹ năng viết của bạn</h1>
        <p>14 kỹ năng nhóm theo sáu mặt của bài viết. Thanh bốn nấc cho biết bạn đã nắm vững đến đâu: Mới bắt đầu, Đang học, Khá, Vững.</p>
      </div>
      {tech && <TechGraphPanel />}
      {data.groups.map((g) => (
        <Card key={g.criterion} title={g.label} aside={<span className="muted small">{g.skills.length} kỹ năng</span>}>
          <div className="grid-2">
            {g.skills.map((s) => (
              <SkillCard key={s.code} skill={s} practice={s.practice_available} grammarCard={s.grammar_card}>
                <div className="row small">
                  <Pill tone="gray">{s.attempts ? `${s.attempts} bài đã làm` : "chưa luyện"}</Pill>
                  {s.recent_accuracy !== null && <Pill tone={s.recent_accuracy >= 0.6 ? "teal" : "orange"}>đúng {Math.round(s.recent_accuracy * 100)}% gần đây</Pill>}
                  {tech && <Pill tone="navy">{s.code}, p = {f2(s.p)}</Pill>}
                </div>
                {s.recent_errors.length > 0 && (
                  <div className="stack" style={{ gap: 6 }}>
                    <span className="muted xs">Lỗi trong bài viết gần nhất</span>
                    <div className="edits" style={{ margin: 0 }}>
                      {s.recent_errors.map((e, i) => (
                        <span key={i} className="edit-chip">{e.orig ? <del>{e.orig}</del> : <span className="muted">thêm</span>}<span aria-hidden>→</span>{e.correction ? <ins>{e.correction}</ins> : <span className="muted">bỏ</span>}</span>
                      ))}
                    </div>
                  </div>
                )}
              </SkillCard>
            ))}
          </div>
        </Card>
      ))}
    </div>
  );
}
