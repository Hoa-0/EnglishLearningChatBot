import { Link } from "react-router";
import { dec2 } from "../components/format";
import { useApi } from "../api/useApi";
import type { EssayListItem, JourneyResponse } from "../api/types";
import { Card } from "../components/Card";
import { Pill } from "../components/Pill";
import { ScoreTrend } from "../components/ScoreTrend";
import { ErrorState, Loading } from "../components/States";
import { useAppData } from "../state/app";

const KIND = { diagnostic: "Bài chẩn đoán", checkpoint: "Bài kiểm tra", rewrite_legacy: "Bài viết lại" } as const;

export function History() {
  const { meta } = useAppData();
  const essays = useApi<EssayListItem[]>("/essays");
  const journey = useApi<JourneyResponse>("/journey");
  if (essays.error) return <ErrorState message={essays.error.message} />;
  if (!essays.data || !meta) return <Loading />;
  const crits = meta.criteria.map((c) => c.code);
  const gc = journey.data?.stages.at(-1)?.goal_criteria ?? [];
  const goal = gc.length > 0 && gc.length <= 2 ? gc[0] : null;
  const list = [...essays.data].reverse();
  return (
    <div className="stack-lg">
      <div className="page-head"><h1>Bài đã viết</h1><p>Mọi bài viết của bạn và điểm qua từng chặng.</p></div>
      <Card title="Điểm qua các bài viết"><ScoreTrend essays={essays.data} goal={goal} meta={meta} margin={meta.ui.error_margin} /></Card>
      <Card title={`${list.length} bài viết`}>
        <div className="essay-list">
          {list.map((e) => {
            const avg = crits.reduce((a, c) => a + e.scores[c], 0) / crits.length;
            return (
              <Link key={e.id} to={`/essays/${e.id}`} className="essay-row">
                <Pill tone={e.kind === "checkpoint" ? "orange" : "teal"}>{KIND[e.kind]}</Pill>
                <span className="essay-row-main"><b>{e.prompt ?? "—"}</b><span className="muted xs">{e.word_count} từ, {new Date(e.created_at.replace(" ", "T") + "Z").toLocaleDateString("vi-VN")}</span></span>
                <span className="num"><span className="muted xs">trung bình </span><b>{dec2(avg)}</b></span>
              </Link>
            );
          })}
        </div>
      </Card>
    </div>
  );
}
