// Tiến bộ: điểm 6 tiêu chí (dải sai số), lỗi trên 100 từ, mức nắm vững từng kỹ năng theo thời gian, cấp CEFR.
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Link } from "react-router";
import { useApi } from "../api/useApi";
import type { EssayListItem, ProgressResponse, VocabProgress } from "../api/types";
import { Card } from "../components/Card";
import { dec1 } from "../components/format";
import { ScoreTrend } from "../components/ScoreTrend";
import { ErrorState, Loading } from "../components/States";
import { critLabel, useAppData } from "../state/app";

// Bảng màu phân loại của skill dataviz (đã kiểm CVD/tương phản trên nền trắng), dùng theo thứ tự cố định.
const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"];
const AXIS = { fontSize: 12, fill: "#4A5B59" };
const toMs = (at: string) => new Date(at.replace(" ", "T") + "Z").getTime();
const day = (ms: number) => new Date(ms).toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit" });
const pct = (p: number) => `${Math.round(p * 100)}%`;

function MasteryChart({ data, kcs, labels, essays }: { data: ProgressResponse["mastery"]; kcs: string[]; labels: Record<string, string>; essays: number[] }) {
  const [table, setTable] = useState(false);
  const series = kcs.filter((k) => data[k]?.length).map((k, i) => ({ kc: k, color: SERIES[i % SERIES.length],
    points: data[k].map((h) => ({ t: toMs(h.at), p: h.p })) }));
  if (series.length === 0) return <p className="muted">Chưa có dữ liệu cho nhóm này.</p>;
  const all = series.flatMap((s) => s.points.map((x) => x.t));
  const [lo, hi] = [Math.min(...all), Math.max(...all)];
  // Mức nắm vững giữ nguyên tới lần cập nhật sau: kéo mỗi đường tới mốc cuối để kỹ năng ít luyện vẫn thấy rõ.
  for (const s of series) { const last = s.points.at(-1)!; if (last.t < hi) s.points.push({ t: hi, p: last.p }); }
  return (
    <div className="stack">
      <div className="spread">
        <div className="legend">{series.map((s) => <span key={s.kc}><i style={{ background: s.color }} />{labels[s.kc] ?? s.kc}</span>)}</div>
        <button className="btn quiet sm" onClick={() => setTable((t) => !t)}>{table ? "Xem biểu đồ" : "Xem dạng bảng"}</button>
      </div>
      {table ? (
        <table className="compare">
          <thead><tr><th>Kỹ năng</th><th>Đầu</th><th>Hiện tại</th><th>Số lần cập nhật</th></tr></thead>
          <tbody>{series.map((s) => <tr key={s.kc}><td>{labels[s.kc]}</td><td>{pct(s.points[0].p)}</td><td>{pct(s.points.at(-1)!.p)}</td><td>{s.points.length}</td></tr>)}</tbody>
        </table>
      ) : (
        <div style={{ width: "100%", height: 220 }}>
          <ResponsiveContainer>
            <LineChart margin={{ top: 8, right: 16, bottom: 0, left: -12 }}>
              <CartesianGrid stroke="#E6EEED" vertical={false} />
              <XAxis dataKey="t" type="number" domain={[lo, hi === lo ? lo + 86400000 : hi]} tickFormatter={day} tick={AXIS} tickLine={false} axisLine={{ stroke: "#D5E2E0" }} />
              <YAxis domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} tickFormatter={pct} tick={AXIS} tickLine={false} axisLine={false} />
              <ReferenceLine y={0.75} stroke="#7A8B89" strokeDasharray="4 4" />
              {essays.map((t) => <ReferenceLine key={t} x={t} stroke="#C9D6D4" />)}
              <Tooltip labelFormatter={(v) => new Date(Number(v)).toLocaleString("vi-VN")} formatter={(v, n) => [pct(Number(v)), labels[String(n)] ?? String(n)]} />
              {series.map((s) => <Line key={s.kc} name={s.kc} data={s.points} dataKey="p" type="stepAfter" stroke={s.color} strokeWidth={2} dot={false} activeDot={{ r: 5 }} isAnimationActive={false} />)}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
      <p className="muted xs">Vạch đứt: ngưỡng vững 75%. Vạch dọc: các bài viết.</p>
    </div>
  );
}

function ErrorsChart({ rows }: { rows: { name: string; v: number }[] }) {
  if (rows.length === 0) return <p className="muted">Chưa có bài viết nào được tìm lỗi chi tiết (cần máy phục vụ khi chấm).</p>;
  return (
    <div style={{ width: "100%", height: 200 }}>
      <ResponsiveContainer>
        <BarChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: -18 }}>
          <CartesianGrid stroke="#E6EEED" vertical={false} />
          <XAxis dataKey="name" tick={AXIS} tickLine={false} axisLine={{ stroke: "#D5E2E0" }} />
          <YAxis tick={AXIS} tickLine={false} axisLine={false} allowDecimals={false} />
          <Tooltip formatter={(v) => [dec1(Number(v)), "lỗi / 100 từ"]} cursor={{ fill: "#F1F6F5" }} />
          <Bar dataKey="v" fill={SERIES[0]} radius={[4, 4, 0, 0]} maxBarSize={36} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

// Từ vựng: số nhóm đã vững theo cấp và số thẻ trong từng hộp Leitner (bảng đơn giản, không biểu đồ).
function VocabCard({ v }: { v: VocabProgress }) {
  const boxes = Object.entries(v.boxes).sort(([a], [b]) => Number(a) - Number(b));
  return (
    <Card title="Từ vựng" aside={<Link to="/words" className="small">Học từ</Link>}>
      <table className="compare">
        <thead><tr><th>Cấp</th><th>Nhóm đã vững</th></tr></thead>
        <tbody>{v.levels.map((l) => <tr key={l.level}><td>{l.level}</td><td className="num">{l.mastered}/{l.groups}</td></tr>)}</tbody>
      </table>
      <p className="muted small" style={{ marginTop: 10 }}>
        {v.cards === 0 ? "Chưa có thẻ từ nào." : `${v.cards} thẻ đang ôn — ${boxes.map(([b, n]) => `hộp ${b}: ${n}`).join(", ")}. Hộp càng cao, từ càng được nhắc thưa.`}
      </p>
    </Card>
  );
}

export function Progress() {
  const { meta } = useAppData();
  const r = useApi<ProgressResponse>("/progress");
  const essays = useApi<EssayListItem[]>("/essays");
  const [crit, setCrit] = useState<string | null>(null);
  const d = r.data;
  const essayTimes = useMemo(() => (d?.essays ?? []).map((e) => toMs(e.created_at)), [d]);
  if (r.error) return <ErrorState message={r.error.message} />;
  if (!d || !meta) return <Loading />;
  if (d.essays.length === 0) return <div className="stack-lg"><div className="page-head"><h1>Tiến bộ</h1></div><p>Hãy <Link to="/onboarding/write">viết bài đầu tiên</Link> để bắt đầu theo dõi.</p>{d.vocab.cards > 0 && <VocabCard v={d.vocab} />}</div>;
  const group = crit ?? meta.criteria[0].code;
  const kcs = meta.kcs.filter((k) => k.criterion === group).map((k) => k.code);
  const name = (i: number) => (i === 0 ? "Bài đầu" : `Kiểm tra ${i}`);
  const errRows = d.essays.flatMap((e, i) => (e.errors_per_100 == null ? [] : [{ name: name(i), v: e.errors_per_100 }]));
  const g = d.profile.grammar, w = d.profile.writing;
  const band = (lo: string | null, hi: string | null) => (lo === hi ? lo : `${lo}–${hi}`);
  const s = d.summary;
  return (
    <div className="stack-lg">
      <div className="page-head"><h1>Tiến bộ</h1><p>Điểm và mức nắm vững qua thời gian. Điểm mỗi bài có sai số; hãy nhìn xu hướng qua nhiều bài.</p></div>
      <div className="prog-stats">
        <div><b className="num">{s.attempts}</b><span className="muted small">bài đã làm</span></div>
        <div><b className="num">{s.days_active}</b><span className="muted small">ngày học</span></div>
        <div><b className="num">{s.mastered.length}</b><span className="muted small">kỹ năng đã vững</span></div>
        <div><b className="num">{s.reviewing.length}</b><span className="muted small">kỹ năng trong lịch ôn</span></div>
      </div>
      <div className="grid-2" style={{ alignItems: "start" }}>
        <Card title="Điểm qua các bài viết">{essays.data ? <ScoreTrend essays={essays.data} goal={null} meta={meta} margin={meta.ui.error_margin} height={220} /> : <Loading />}</Card>
        <Card title="Lỗi trên 100 từ"><ErrorsChart rows={errRows} /></Card>
      </div>
      <Card title="Mức nắm vững theo thời gian" aside={
        <select className="select" value={group} onChange={(e) => setCrit(e.target.value)} aria-label="Nhóm kỹ năng">
          {meta.criteria.map((c) => <option key={c.code} value={c.code}>{critLabel(meta, c.code)}</option>)}
        </select>}>
        <MasteryChart data={d.mastery} kcs={kcs} labels={d.labels} essays={essayTimes} />
      </Card>
      <Card title="Cấp CEFR">
        <table className="compare">
          <thead><tr><th>Nguồn</th><th>Cấp</th></tr></thead>
          <tbody>
            {d.essays.map((e, i) => <tr key={e.id}><td>{name(i)}</td><td>{e.cefr ? band(e.cefr.low, e.cefr.high) : "—"}</td></tr>)}
            <tr><td>Ngữ pháp (bài kiểm tra đầu vào)</td><td>{g && g.status === "done" ? band(g.level_low, g.level_high) : <Link to="/placement">Chưa làm</Link>}</td></tr>
            {w && <tr><td>Viết (bài viết đầu)</td><td>{band(w.level_low, w.level_high)}</td></tr>}
          </tbody>
        </table>
        <p className="muted xs">Cấp viết là khoảng ước lượng từ điểm bài viết; cấp ngữ pháp là ước lượng thô từ 16 câu.</p>
      </Card>
      <VocabCard v={d.vocab} />
      <Card title="Đọc hiểu" aside={<Link to="/reading" className="small">Đọc bài</Link>}>
        <p className="muted small">Đã đọc {d.reading.read} bài{Object.keys(d.reading.by_level).length ? ` (${Object.entries(d.reading.by_level).map(([k, v]) => `${k}: ${v}`).join(", ")})` : ""}.</p>
        <table className="compare">
          <thead><tr><th>Kỹ năng đọc</th><th>Mức nắm vững</th></tr></thead>
          <tbody>{d.reading.skills.map((s) => <tr key={s.skill}><td>{s.label}</td><td className="num">{s.practiced ? `${Math.round(s.p * 100)}% (${s.level.label})` : "chưa luyện"}</td></tr>)}</tbody>
        </table>
      </Card>
      <Card title="Giao tiếp" aside={<Link to="/talk" className="small">Trò chuyện</Link>}>
        <p className="muted small">Đã xong {d.talk.sessions} phiên; làm được {d.talk.goals_done}/{d.talk.goals_total} việc trong các mục tiêu đã chấm.</p>
        <table className="compare">
          <thead><tr><th>Trình độ</th><th>Mức Giao tiếp</th></tr></thead>
          <tbody>{d.talk.levels.map((m) => <tr key={m.level}><td>{m.level}</td><td className="num">{m.practiced ? `${Math.round(m.p * 100)}% (${m.label})` : "chưa luyện"}</td></tr>)}</tbody>
        </table>
      </Card>
    </div>
  );
}
