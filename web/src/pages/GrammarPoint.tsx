// Một điểm ngữ pháp: quy tắc và ví dụ (chỉ khi đã kiểm tay), kết quả đã làm, nút luyện 5 câu.
import { Link, useParams } from "react-router";
import { useApi } from "../api/useApi";
import type { GrammarPointDetail } from "../api/types";
import { Card } from "../components/Card";
import { PointPracticeButton } from "../components/PointPracticeButton";
import { ErrorState, Loading } from "../components/States";

export const pointStat = (p: { n: number; recent_n: number; recent_correct: number }) =>
  p.n === 0 ? "Chưa làm bài nào" : `Đúng ${p.recent_correct}/${p.recent_n} lần gần nhất`;

export function GrammarPoint() {
  const { id = "" } = useParams();
  const { data: p, error } = useApi<GrammarPointDetail>(`/grammar/points/${encodeURIComponent(id)}`);
  if (error) return <ErrorState message={error.status === 404 ? "Không có điểm ngữ pháp này." : error.message}
    action={<Link className="btn ghost sm" to="/grammar">Về trang ngữ pháp</Link>} />;
  if (!p) return <Loading />;
  return (
    <div className="stack-lg kb-detail">
      <div className="page-head">
        <Link to="/grammar" className="muted small">← Ngữ pháp</Link>
        <h1>{p.name_vi}</h1>
        <p>Thuộc kỹ năng <Link to={`/grammar/${p.kc}`}>{p.kc_label}</Link>{p.level ? ` · mức nắm vững: ${p.level.label}` : ""}.</p>
      </div>
      <Card title="Quy tắc">
        {p.rule_vi ? (
          <div className="stack">
            <p>{p.rule_vi}</p>
            <ul className="plain-list">{(p.examples ?? []).map((e, i) => (
              <li key={i}><div><span className="pill red">Sai</span> <span lang="en">{e.wrong}</span></div>
                <div><span className="pill fix">Đúng</span> <span lang="en">{e.right}</span></div></li>))}</ul>
          </div>
        ) : <p className="muted">Quy tắc và ví dụ của điểm này đang chờ kiểm tay; bạn vẫn luyện được ngay.</p>}
      </Card>
      <Card title="Luyện tập">
        <p>{pointStat(p)} · kho có {p.exercises} bài cho điểm này. Mỗi câu cập nhật mức nắm vững của kỹ năng {p.kc_label.toLowerCase()}.</p>
        <PointPracticeButton id={p.id} name={p.name_vi} disabled={p.exercises === 0} className="btn" />
      </Card>
    </div>
  );
}
