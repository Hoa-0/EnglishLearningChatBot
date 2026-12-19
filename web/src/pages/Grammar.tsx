import { Link, useParams } from "react-router";
import { useApi } from "../api/useApi";
import type { GrammarCard, GrammarSummary } from "../api/types";
import { Card } from "../components/Card";
import { KbSearch } from "../components/KbSearch";
import { Pill } from "../components/Pill";
import { PracticeButton } from "../components/PracticeButton";
import { ErrorState, Loading } from "../components/States";
import { critLabel, useAppData } from "../state/app";

// Danh sách thẻ ngữ pháp (chỉ thẻ đã kiểm tay), nhóm theo mặt của bài viết, kèm ô tìm kiếm chung.
export function Grammar() {
  const { meta } = useAppData();
  const { data, error } = useApi<{ cards: GrammarSummary[] }>("/kb/grammar");
  const order = meta?.criteria.map((c) => c.code) ?? [];
  const cards = data?.cards ?? [];
  // Thẻ có tiêu chí không nằm trong meta vẫn hiện (nhóm "Khác") để trang không trống.
  const other = cards.filter((x) => !order.includes(x.criterion));
  const groups = [...order.map((c) => ({ c, title: critLabel(meta, c), cards: cards.filter((x) => x.criterion === c) })),
                  { c: "_other", title: "Khác", cards: other }].filter((g) => g.cards.length > 0);
  return (
    <div className="stack-lg">
      <div className="page-head">
        <h1>Ngữ pháp</h1>
        <p>Thẻ ngữ pháp cho từng kỹ năng viết: quy tắc ngắn, ví dụ sai và đúng, lỗi người Việt hay gặp, và bài luyện ngay bên dưới.</p>
      </div>
      <KbSearch />
      {error ? <ErrorState message={error.message} /> : !data || !meta ? <Loading /> : groups.length === 0 ? (
        <Card><p className="muted">Thẻ ngữ pháp đang được kiểm tay, sẽ hiện ở đây khi xong.</p></Card>
      ) : groups.map((g) => (
        <Card key={g.c} title={g.title}>
          <div className="grid-2">
            {g.cards.map((c) => (
              <Link key={c.kc} to={`/grammar/${c.kc}`} className="kb-card">
                <span className="spread"><b>{c.title}</b><Pill tone="gray">{c.cefr}</Pill></span>
                <span className="muted small">{c.rule}</span>
              </Link>
            ))}
          </div>
        </Card>
      ))}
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
