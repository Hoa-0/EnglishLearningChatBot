import { useState } from "react";
import { Link, useParams } from "react-router";
import { useApi } from "../api/useApi";
import type { VocabEntry, VocabPage } from "../api/types";
import { Card } from "../components/Card";
import { KbSearch } from "../components/KbSearch";
import { Pill } from "../components/Pill";
import { ErrorState, Loading } from "../components/States";

const LEVELS = [{ v: "", label: "Tất cả" }, ...["A1", "A2", "B1", "B2", "C1", "C2"].map((v) => ({ v, label: v })),
  { v: "none", label: "Chưa xếp cấp" }];

function Meaning({ w }: { w: VocabEntry }) {
  if (!w.meaning_vi) return <span className="muted">{w.definition_en}</span>;
  return <>{w.meaning_vi}{w.meaning_vi_label && <span className="kb-machine"> ({w.meaning_vi_label})</span>}</>;
}

// Danh sách từ NGSL theo thứ hạng, lọc theo cấp, phân trang, kèm ô tìm kiếm chung.
export function Vocab() {
  const [cefr, setCefr] = useState("");
  const [page, setPage] = useState(1);
  const { data, error } = useApi<VocabPage>(`/kb/vocab?page=${page}${cefr ? `&cefr=${cefr}` : ""}`);
  const pages = data ? Math.max(1, Math.ceil(data.total / data.size)) : 1;
  return (
    <div className="stack-lg">
      <div className="page-head">
        <h1>Từ vựng</h1>
        <p>2.800 từ thông dụng nhất của tiếng Anh (NGSL), kèm cấp độ, định nghĩa tiếng Anh dễ và nghĩa tiếng Việt.</p>
      </div>
      <KbSearch placeholder="Tìm từ: avoid, tránh, went…" />
      <Card title="Danh sách từ" aside={
        <label className="row small">Cấp
          <select className="select" value={cefr} onChange={(e) => { setCefr(e.target.value); setPage(1); }}>
            {LEVELS.map((l) => <option key={l.v} value={l.v}>{l.label}</option>)}
          </select>
        </label>}>
        {error ? <ErrorState message={error.message} /> : !data ? <Loading /> : data.total === 0 ? (
          <p className="muted">Chưa có từ nào. Danh sách từ vựng chưa được nạp (scripts/build_kb.py).</p>
        ) : (
          <>
            <ul className="kb-words">
              {data.words.map((w) => (
                <li key={w.word}>
                  <Link to={`/vocab/${encodeURIComponent(w.word)}`}><b lang="en">{w.word}</b></Link>
                  <span className="muted xs">{w.pos.join(", ")}</span>
                  {w.cefr && <span className="kb-level">{w.cefr}</span>}
                  <span className="small kb-meaning"><Meaning w={w} /></span>
                </li>
              ))}
            </ul>
            <div className="row kb-pager">
              <button className="btn ghost sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Trang trước</button>
              <span className="muted small">Trang {page}/{pages} · {data.total} từ</span>
              <button className="btn ghost sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Trang sau</button>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}

// Một mục từ: từ loại, cấp theo từ loại, định nghĩa, nghĩa tiếng Việt (nhãn máy sinh nếu chưa kiểm), nguồn.
export function VocabEntryPage() {
  const { word = "" } = useParams();
  const { data: w, error } = useApi<VocabEntry>(`/kb/vocab/${encodeURIComponent(word)}`);
  if (error) return (
    <ErrorState message={error.message} action={<Link className="btn ghost sm" to="/vocab">Về danh sách từ vựng</Link>} />
  );
  if (!w) return <Loading />;
  return (
    <div className="stack-lg kb-detail">
      <div className="page-head">
        <Link to="/vocab" className="muted small">← Từ vựng</Link>
        <h1 lang="en">{w.word}</h1>
        <div className="row">
          {w.cefr_by_pos.length > 0 ? w.cefr_by_pos.map(([p, l]) => <Pill key={p + l} tone="gray">{p} · {l}</Pill>)
            : <Pill tone="gray">chưa xếp cấp</Pill>}
          {w.word !== word.toLowerCase() && <span className="muted small">dạng gốc của “{word}”</span>}
        </div>
      </div>
      <Card title="Nghĩa">
        <dl className="kv kb-kv">
          {w.meaning_vi && <><dt>Tiếng Việt</dt><dd><Meaning w={w} /></dd></>}
          <dt>Tiếng Anh</dt><dd lang="en">{w.definition_en}</dd>
          {w.example_en && <><dt>Ví dụ</dt><dd lang="en">{w.example_en}</dd></>}
          {w.forms.length > 1 && <><dt>Dạng khác</dt><dd lang="en">{w.forms.filter((f) => f !== w.word).join(", ")}</dd></>}
        </dl>
      </Card>
      <p className="muted xs">Nguồn: {w.source}. {w.license}.</p>
    </div>
  );
}
