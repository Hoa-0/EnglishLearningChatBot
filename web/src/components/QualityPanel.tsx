import type { EssayResult, Meta } from "../api/types";
import { critLabel } from "../state/app";
import { ScoreBar } from "./ScoreBar";

// Chất lượng bài theo sáu mặt: thanh điểm và một câu mô tả mức của từng mặt.
export function QualityPanel({ essay, meta }: { essay: EssayResult; meta: Meta }) {
  return (
    <div className="quality">
      {meta.criteria.map(({ code }) => (
        <div key={code} className="quality-row">
          <ScoreBar name={critLabel(meta, code)} value={essay.scores[code].value} label={essay.scores[code].label}
            level={essay.scores[code].level} threshold={essay.tech.threshold} goal={essay.goal_criteria.includes(code)} />
          <p className="quality-desc">{essay.analysis.levels[code]}</p>
        </div>
      ))}
      <p className="muted xs">Vạch đậm là ngưỡng {essay.tech.threshold.toString().replace(".", ",")}: thấp hơn ngưỡng thì nên luyện.</p>
    </div>
  );
}

// Điểm mạnh và chỗ cần luyện, gọi tên theo sáu mặt.
export function StrengthsWeaknesses({ essay, meta }: { essay: EssayResult; meta: Meta }) {
  const { strengths, weaknesses } = essay.analysis;
  const names = (cs: string[]) => cs.map((c) => critLabel(meta, c));
  const below = weaknesses.some((c) => essay.scores[c].value < essay.tech.threshold);   // mục tiêu dự phòng: 2 mặt thấp nhất
  return (
    <div className="sw">
      <div className="sw-col good">
        <h4>Làm tốt</h4>
        {strengths.length ? <ul>{names(strengths).map((n) => <li key={n}>{n}</li>)}</ul>
          : <p className="muted small">Chưa có mặt nào nổi bật; các mặt đều còn dưới ngưỡng.</p>}
      </div>
      <div className="sw-col weak">
        <h4>{below ? "Cần luyện" : "Có thể luyện thêm"}</h4>
        {weaknesses.length ? <ul>{names(weaknesses).map((n) => <li key={n}>{n}</li>)}</ul>
          : <p className="muted small">Không có.</p>}
      </div>
    </div>
  );
}
