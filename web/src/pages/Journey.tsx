import { useState } from "react";
import { useNavigate } from "react-router";
import { post } from "../api/client";
import { useApi } from "../api/useApi";
import type { JourneyResponse } from "../api/types";
import { StageMap } from "../components/StageMap";
import { ErrorState, Loading } from "../components/States";
import { TechPanel, f2, f3 } from "../components/TechPanel";
import { Button } from "../components/Button";
import { useAppData } from "../state/app";

export function Journey() {
  const { meta, reloadMe } = useAppData();
  const { data, error } = useApi<JourneyResponse>("/journey");
  const nav = useNavigate();
  const [starting, setStarting] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (error) return <ErrorState message={error.message} />;
  if (!data || !meta) return <Loading />;
  const start = async () => {
    setStarting(true);
    try { await post("/journey/stages"); await reloadMe(); nav("/practice"); } catch (e) { setErr((e as Error).message); setStarting(false); }
  };
  return (
    <div className="stack-lg">
      <div className="page-head">
        <h1>Hành trình viết</h1>
        <p>Mỗi chặng gồm {meta.app.path_length} bài ngắn chọn theo kỹ năng bạn còn yếu, kết thúc bằng một bài viết kiểm tra. Bấm vào một bài đã làm để xem lại.</p>
      </div>
      {err && <div className="error-box">{err}</div>}
      {data.stages.length === 0 ? (
        <div className="card stack" style={{ maxWidth: 640 }}>
          <h3>{data.phase === "no_essay" ? "Bắt đầu bằng một bài viết" : "Chặng 1 đã sẵn sàng"}</h3>
          <p className="muted">{data.phase === "no_essay" ? "Bài viết đầu tiên giúp chọn kỹ năng cho chặng 1." : "Kỹ năng được chọn theo bài viết đầu tiên của bạn."}</p>
          <div>{data.phase === "no_essay" ? <Button variant="primary" onClick={() => nav("/onboarding/write")}>Viết bài đầu tiên</Button>
            : <Button variant="primary" onClick={start} disabled={starting}>Bắt đầu chặng 1</Button>}</div>
        </div>
      ) : <StageMap stages={data.stages} phase={data.phase} meta={meta} onStart={start} starting={starting} />}
      <TechPanel title="Các chặng (lộ trình PathSession)">
        <table>
          <thead><tr><th>Chặng</th><th>path_id</th><th>trạng thái</th><th>tiêu chí mục tiêu</th><th>KC mục tiêu</th><th>đúng</th><th>E_p</th></tr></thead>
          <tbody>{data.stages.map((s) => (
            <tr key={s.path_id}><td>{s.index}</td><td>{s.path_id}</td><td>{s.status}</td><td>{s.goal_criteria.join(", ")}</td>
              <td>{s.goal_skills.map((k) => k.code).join(" ")}</td><td>{s.steps.filter((x) => x.correct).length}/{s.steps.length}</td>
              <td>{f3(s.checkpoint?.e_p)}</td></tr>))}</tbody>
        </table>
        <p style={{ marginTop: 10 }}>Chính sách: <code>{meta.app.policy}</code>, {meta.app.path_length} bài/chặng. Bài kiểm tra lưu với init=False (mastery cộng dồn); chặng sau chọn mục tiêu theo bài viết mới nhất. Mastery bài cuối: {f2(data.stages.at(-1)?.steps.at(-1)?.after)}.</p>
      </TechPanel>
    </div>
  );
}
