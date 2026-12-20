// Sổ lỗi: lỗi trong bài viết và bài làm sai (sau này cả hội thoại), lọc theo kỹ năng và nguồn, mới nhất trước.
import { Link } from "react-router";
import { useState } from "react";
import { useApi } from "../api/useApi";
import type { MistakeItem, MistakesResponse } from "../api/types";
import { Card } from "../components/Card";
import { PracticeButton } from "../components/PracticeButton";
import { ErrorState, Loading } from "../components/States";
import { diffWords } from "../components/diff";
import { useAppData } from "../state/app";

const SOURCE = { essay: "Bài viết", exercise: "Bài tập", conversation: "Hội thoại" } as const;

function Diff({ a, b, side }: { a: string; b: string; side: "wrong" | "right" }) {
  const words = side === "wrong" ? diffWords(b, a) : diffWords(a, b);
  return <span lang="en">{words.map((w, i) => <span key={i}>{i > 0 && " "}{w.changed ? (side === "wrong" ? <del className="bad">{w.text}</del> : <ins className="good">{w.text}</ins>) : w.text}</span>)}</span>;
}

function Row({ m, practice }: { m: MistakeItem; practice: boolean }) {
  const date = new Date(m.created_at.replace(" ", "T") + "Z").toLocaleDateString("vi-VN");
  return (
    <li className="mistake">
      <div className="spread"><b>{m.label}</b><span className="muted xs">{SOURCE[m.source]}, {date}</span></div>
      <p className="mistake-line"><span className="muted xs">Bạn viết</span> <Diff a={m.original} b={m.correction} side="wrong" /></p>
      <p className="mistake-line"><span className="muted xs">Sửa lại</span> <Diff a={m.original} b={m.correction} side="right" /></p>
      <div className="row">
        {m.link && <Link to={m.link} className="small">{m.source === "conversation" ? "Xem hội thoại" : "Xem bài viết"}</Link>}
        {practice && <PracticeButton kc={m.kc} label="Luyện kỹ năng này" />}
      </div>
    </li>
  );
}

export function Mistakes() {
  const { meta } = useAppData();
  const [kc, setKc] = useState("");
  const [source, setSource] = useState("");
  const q = new URLSearchParams({ ...(kc && { kc }), ...(source && { source }) }).toString();
  const r = useApi<MistakesResponse>(`/mistakes${q ? `?${q}` : ""}`);
  if (r.error) return <ErrorState message={r.error.message} />;
  if (!meta) return <Loading />;
  const d = r.data;
  const label = (code: string) => meta.kcs.find((k) => k.code === code)?.label ?? code;
  const week = d ? Object.entries(d.counts_7d).sort((a, b) => b[1] - a[1]) : [];
  return (
    <div className="stack-lg">
      <div className="page-head"><h1>Sổ lỗi</h1><p>Lỗi trong bài viết và bài luyện làm sai, gom về một chỗ để xem lại theo kỹ năng.</p></div>
      <div className="row">
        <label className="small">Kỹ năng{" "}
          <select className="select" value={kc} onChange={(e) => setKc(e.target.value)}>
            <option value="">Tất cả</option>
            {meta.kcs.map((k) => <option key={k.code} value={k.code}>{k.label}</option>)}
          </select>
        </label>
        <label className="small">Nguồn{" "}
          <select className="select" value={source} onChange={(e) => setSource(e.target.value)}>
            <option value="">Tất cả</option><option value="essay">Bài viết</option><option value="exercise">Bài tập</option>
          </select>
        </label>
      </div>
      {!d ? <Loading /> : d.total === 0 ? (
        <Card><p>Chưa có lỗi nào được ghi. Lỗi sẽ xuất hiện ở đây khi bạn <Link to="/onboarding/write">viết bài</Link> hoặc làm sai một bài luyện.</p></Card>
      ) : (
        <>
          {week.length > 0 && (
            <Card title="7 ngày qua">
              <div className="row">{week.map(([k, n]) => <button key={k} type="button" className="pill gray" onClick={() => setKc(k)}>{label(k)}: {n}</button>)}</div>
            </Card>
          )}
          <Card title={`${d.items.length} lỗi${kc || source ? " khớp bộ lọc" : ""}`}>
            {d.items.length === 0 ? <p className="muted">Không có lỗi nào khớp bộ lọc.</p> : (
              <ul className="plain-list">{d.items.map((m) => <Row key={m.id} m={m} practice={d.practice_kcs.includes(m.kc)} />)}</ul>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
