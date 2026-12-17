import { Link } from "react-router";
import { useApi } from "../api/useApi";
import type { EssayListItem, JourneyResponse, SkillsResponse } from "../api/types";
import { Card } from "../components/Card";
import { ContinueCard } from "../components/ContinueCard";
import { ScoreTrend } from "../components/ScoreTrend";
import { SkillMeter } from "../components/SkillMeter";
import { Loading } from "../components/States";
import { useAppData } from "../state/app";

const SOON = [
  { to: "/grammar", ico: "📘", t: "Ngữ pháp", d: "Thẻ quy tắc và bài luyện" },
  { to: "/vocab", ico: "🔤", t: "Từ vựng", d: "Học từ theo chủ đề, ôn đúng lúc" },
  { to: "/reading", ico: "📖", t: "Đọc hiểu", d: "Bài đọc theo trình độ" },
  { to: "/talk", ico: "💬", t: "Giao tiếp", d: "Trò chuyện theo tình huống" },
];

export function Home() {
  const { me, meta, reloadMe } = useAppData();
  const skills = useApi<SkillsResponse>("/skills");
  const essays = useApi<EssayListItem[]>("/essays");
  const journey = useApi<JourneyResponse>("/journey");
  if (!me || !meta) return <Loading />;
  const weakest = (skills.data?.groups.flatMap((g) => g.skills) ?? []).filter((s) => s.p != null).sort((a, b) => (a.p ?? 0) - (b.p ?? 0)).slice(0, 3);
  const last = journey.data?.stages.at(-1);
  const gc = last?.goal_criteria ?? [];
  const goal = gc.length > 0 && gc.length <= 2 ? gc[0] : null;
  const hour = new Date().getHours();
  const hello = hour < 11 ? "Chào buổi sáng" : hour < 18 ? "Chào buổi chiều" : "Chào buổi tối";
  return (
    <div className="stack-lg">
      <div className="page-head"><h1>{hello}, {me.user}</h1></div>
      <ContinueCard me={me} onChanged={reloadMe} />
      <div className="grid-2" style={{ alignItems: "start" }}>
        <Card title="Kỹ năng cần chú ý nhất" aside={<Link to="/skills" className="small">Tất cả kỹ năng</Link>}>
          {weakest.length === 0 ? <p className="muted">Viết bài đầu tiên để biết kỹ năng của bạn.</p> : (
            <div className="stack">
              {weakest.map((s) => (
                <div key={s.code} className="weak-row">
                  <div><b>{s.label}</b><div className="muted xs">{s.attempts ? `${s.attempts} bài đã làm` : "chưa luyện"}</div></div>
                  <div style={{ width: 170 }}><SkillMeter level={s.level} label={s.level_label} /></div>
                </div>
              ))}
            </div>
          )}
        </Card>
        <Card title="Điểm bài viết qua các chặng" aside={<Link to="/history" className="small">Bài đã viết</Link>}>
          {essays.data ? <ScoreTrend essays={essays.data} goal={goal} meta={meta} margin={meta.ui.error_margin} height={210} /> : <Loading />}
        </Card>
      </div>
      <section>
        <div className="spread" style={{ marginBottom: 12 }}><h3>Sắp có thêm</h3><span className="muted small">Khung cho các kỹ năng của giai đoạn 2</span></div>
        <div className="soon-grid">
          {SOON.map((s) => (
            <Link key={s.to} to={s.to} className="soon-tile">
              <span className="soon-tile-ico" aria-hidden>{s.ico}</span>
              <b>{s.t}</b><span className="muted small">{s.d}</span>
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}
