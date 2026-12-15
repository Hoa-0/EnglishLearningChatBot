import { Link, useParams } from "react-router";
import { useApi } from "../api/useApi";
import type { GrammarCard, GrammarPointsResponse, GrammarSummary } from "../api/types";
import { Card } from "../components/Card";
import { KbSearch } from "../components/KbSearch";
import { Pill } from "../components/Pill";
import { PointPracticeButton } from "../components/PointPracticeButton";
import { PracticeButton } from "../components/PracticeButton";
import { ErrorState, Loading } from "../components/States";
import { critLabel, useAppData } from "../state/app";
import { pointStat } from "./GrammarPoint";

// Trang luyện ngữ pháp: 9 kỹ năng ngữ pháp, mỗi kỹ năng chia thành điểm nhỏ (tỉ lệ đúng gần đây, nút luyện 5 câu),
// link tới thẻ kỹ năng; cuối trang là thẻ của các kỹ năng viết khác. Ô tìm kiếm chung giữ ở đầu.
export function Grammar() {
  const pts = useApi<GrammarPointsResponse>("/grammar/points");
  const { data, error } = useApi<{ cards: GrammarSummary[] }>("/kb/grammar");
  const cards = data?.cards ?? [];
  const hasCard = new Set(cards.map((c) => c.kc));
  const others = cards.filter((c) => pts.data?.other_kcs.includes(c.kc));
  return (
    <div className="stack-lg">
      <div className="page-head">
        <h1>Ngữ pháp</h1>
        <p>Mỗi kỹ năng ngữ pháp được chia thành các điểm nhỏ. Chọn điểm bạn hay sai để luyện 5 câu; mỗi câu vẫn cập nhật mức nắm vững của kỹ năng.</p>
      </div>
      <KbSearch />
      {pts.error || error ? <ErrorState message={(pts.error ?? error)!.message} /> : !pts.data || !data ? <Loading /> : (
        <>
          {pts.data.kcs.map((k) => (
            <Card key={k.kc} title={k.label} aside={
              <span className="row small">{k.level && <span className="muted">{k.level.label}</span>}
                {hasCard.has(k.kc) && <Link to={`/grammar/${k.kc}`}>Thẻ kỹ năng</Link>}</span>}>
              <ul className="point-list">
                {k.points.map((p) => (
                  <li key={p.id} className="point-row">
                    <div>
                      <Link to={`/grammar/point/${p.id}`}><b>{p.name_vi}</b></Link>
                      <div className="muted xs">{pointStat(p)}{p.exercises === 0 ? " · chưa có bài trong kho" : ""}</div>
                    </div>
                    <PointPracticeButton id={p.id} name={p.name_vi} disabled={p.exercises === 0} />
                  </li>
                ))}
              </ul>
            </Card>
          ))}
          {others.length > 0 && (
            <Card title="Kỹ năng viết khác">
              <div className="grid-2">
                {others.map((c) => (
                  <Link key={c.kc} to={`/grammar/${c.kc}`} className="kb-card">
                    <span className="spread"><b>{c.title}</b><Pill tone="gray">{c.cefr}</Pill></span>
                    <span className="muted small">{c.rule}</span>
                  </Link>
                ))}
              </div>
            </Card>
          )}
        </>
      )}
    </div>
  );
}

// Một thẻ ngữ pháp đầy đủ.
export function GrammarCardPage() {
  const { kc = "" } = useParams();
  const { meta } = useAppData();
  const { data: c, error } = useApi<GrammarCard>(`/kb/grammar/${encodeURIComponent(kc)}`);
  if (error) return (
    <ErrorState message={error.status === 404 ? "Thẻ này chưa sẵn sàng." : error.message}
      action={<Link className="btn ghost sm" to="/grammar">Về danh sách thẻ ngữ pháp</Link>} />
  );
  if (!c) return <Loading />;
  return (
    <div className="stack-lg kb-detail">
      <div className="page-head">
        <Link to="/grammar" className="muted small">← Ngữ pháp</Link>
        <h1>{c.title}</h1>
        <div className="row"><Pill tone="gray">Cấp {c.cefr}</Pill><Pill>{critLabel(meta, c.criterion)}</Pill></div>
      </div>
      <Card title="Quy tắc">
        <p>{c.rule}</p>
        {c.points.length > 0 && <ul className="kb-points">{c.points.map((p, i) => <li key={i}>{p}</li>)}</ul>}
      </Card>
      <Card title="Ví dụ">
        <div className="stack">
          {c.pairs.map((p, i) => (
            <div key={i} className="example" lang="en">
              <span className="w">{p.wrong}</span>
              <span className="r">{p.right}</span>
              {p.explanation && <span className="muted small" lang="vi">{p.explanation}</span>}
            </div>
          ))}
        </div>
      </Card>
      <Card title="Vì sao người Việt hay sai">
        <p>{c.cause_vi}</p>
      </Card>
      {(c.practice_available || c.see_also.length > 0) && (
        <div className="row">
          {c.practice_available && <PracticeButton kc={c.kc} label="Luyện thêm kỹ năng này" className="btn sm" />}
          {c.see_also.length > 0 && <span className="muted small">Liên quan:</span>}
          {c.see_also.map((s) => s.available
            ? <Link key={s.kc} className="btn quiet sm" to={`/grammar/${s.kc}`}>{s.title}</Link>
            : <span key={s.kc} className="muted small">{s.title}</span>)}
        </div>
      )}
      <p className="muted xs">Nguồn: {c.sources.join("; ")}. {c.license}.</p>
    </div>
  );
}
