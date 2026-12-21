import { useState } from "react";
import { dec2 } from "../components/format";
import { useLocation, useNavigate, useParams } from "react-router";
import { post } from "../api/client";
import { useApi } from "../api/useApi";
import type { EssayResult as Result } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { CompareScores } from "../components/CompareScores";
import { Pill } from "../components/Pill";
import { CefrBadge, CefrProbs } from "../components/CefrBadge";
import { ErrorOverview } from "../components/ErrorOverview";
import { QualityPanel, StrengthsWeaknesses } from "../components/QualityPanel";
import { StatsRow } from "../components/StatsRow";
import { SentenceMarks } from "../components/SentenceMarks";
import { EssayHighlighter } from "../components/EssayHighlighter";
import { SkillCard } from "../components/SkillCard";
import { ErrorState, Loading } from "../components/States";
import { TechPanel, f2, f3 } from "../components/TechPanel";
import { ChatDrawer } from "../components/ChatDrawer";
import { useAppData } from "../state/app";

const KIND = { diagnostic: "Bài chẩn đoán", checkpoint: "Bài kiểm tra", rewrite_legacy: "Bài viết lại" } as const;

function NextAction() {
  const { me, reloadMe } = useAppData();
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (!me) return null;
  if (me.phase === "ready") {
    const n = (me.stage?.index ?? 0) + 1;
    return (
      <div className="stack" style={{ justifyItems: "end" }}>
        <Button variant="primary" size="lg" disabled={busy} onClick={async () => {
          setBusy(true);
          try { await post("/journey/stages"); await reloadMe(); nav("/practice"); } catch (e) { setErr((e as Error).message); setBusy(false); }
        }}>{busy ? "Đang chọn bài…" : `Bắt đầu chặng ${n}`}</Button>
        {err && <span className="error-box">{err}</span>}
      </div>
    );
  }
  if (me.phase === "practice" || me.phase === "reviewing") return <Button variant="primary" size="lg" onClick={() => nav("/practice")}>Tiếp tục luyện tập</Button>;
  if (me.phase === "checkpoint_due") return <Button variant="primary" size="lg" onClick={() => nav("/checkpoint")}>Viết bài kiểm tra</Button>;
  return null;
}

// Sau bài viết đầu: mời làm bài kiểm tra đầu vào (bỏ qua được; vẫn vào lại từ trang chủ).
function PlacementInvite() {
  const nav = useNavigate();
  const { reloadMe } = useAppData();
  const [hidden, setHidden] = useState(false);
  if (hidden) return null;
  return (
    <div className="invite-box" role="region" aria-label="Bài kiểm tra đầu vào">
      <div><b>Làm thêm bài kiểm tra ngắn?</b>
        <p>16 câu, khoảng 10 phút, giúp xác định kỹ năng nào cần luyện trước để chặng đầu chọn bài đúng chỗ.</p></div>
      <div className="row">
        <Button variant="primary" onClick={() => nav("/placement")}>Làm bài kiểm tra</Button>
        <Button variant="ghost" onClick={async () => { setHidden(true); try { await post("/placement/skip"); await reloadMe(); } catch { /* vẫn ẩn */ } }}>Để sau</Button>
      </div>
    </div>
  );
}

export function EssayResult() {
  const { id } = useParams();
  const loc = useLocation();
  const { meta } = useAppData();
  const { data: e, error } = useApi<Result>(`/essays/${id}`);
  const [chat, setChat] = useState(false);
  const [ask, setAsk] = useState<{ label: string; intent: string | null; focus?: number } | null>(null);
  const serveError = (loc.state as { serveError?: string } | null)?.serveError;
  if (error) return <ErrorState message={error.message} />;
  if (!e || !meta) return <Loading text="Đang tải kết quả…" />;
  const crits = meta.criteria.map((c) => c.code);
  const margin = e.tech.error_margin;
  const date = new Date(e.created_at.replace(" ", "T") + "Z").toLocaleDateString("vi-VN");

  return (
    <div className="stack-lg">
      <section className="result-hero">
        <div>
          <div className="row" style={{ marginBottom: 10 }}>
            <Pill tone="orange">{KIND[e.kind]}{e.compare ? ` chặng ${e.compare.stage_index}` : ""}</Pill>
          </div>
          <h1>{e.summary || "Kết quả bài viết"}</h1>
          <p className="meta">Đề: {e.prompt ?? "—"}, {e.word_count} từ, ngày {date}</p>
          {e.analysis.cefr && <CefrBadge cefr={e.analysis.cefr} test={e.analysis.cefr_test} />}
        </div>
        <div className="row">
          <Button variant="ghost" onClick={() => setChat(true)}>Hỏi trợ lý về bài này</Button>
          <NextAction />
        </div>
      </section>
      {serveError && <div className="note-box">{serveError}</div>}
      {e.placement_invite && <PlacementInvite />}

      {e.compare && (
        <Card title="So với bài viết đầu chặng" aside={<span className="muted small">Tiêu chí mục tiêu được tô đậm</span>}>
          <CompareScores before={e.compare.before} after={e.compare.after} goals={e.compare.goal_criteria} meta={meta} margin={margin} />
          <p className="muted small" style={{ marginTop: 12 }}>
            Điểm là ước lượng của mô hình, sai số khoảng ±{dec2(margin)} mỗi tiêu chí: thay đổi nhỏ hơn mức này có thể chỉ là dao động.
          </p>
        </Card>
      )}

      <div className="grid-2" style={{ alignItems: "start" }}>
        <Card title="Chất lượng bài viết theo sáu mặt" aside={<span className="muted xs">thang 1–5, ước lượng</span>}>
          <QualityPanel essay={e} meta={meta} />
        </Card>
        <div className="stack">
          <Card title="Điểm mạnh và chỗ cần luyện"><StrengthsWeaknesses essay={e} meta={meta} /></Card>
          {e.analysis.errors && (
            <Card title="Lỗi trong bài" aside={<span className="muted xs">chỉ tính lỗi mô hình khá chắc</span>}>
              <ErrorOverview errors={e.analysis.errors} meta={meta} />
            </Card>
          )}
          <Card title="Số liệu bài viết"><StatsRow stats={e.analysis.stats} help={meta.analysis.stats_help} /></Card>
        </div>
      </div>

      <Card title="Kỹ năng nên luyện" aside={<span className="muted xs">{e.goal_kcs.length} kỹ năng</span>}>
        {e.goal_kcs.length === 0 ? <p className="muted">Các kỹ năng của phần mục tiêu đều đã vững.</p> : (
          <div className="stack">
            <div className="grid-2">
              {e.goal_kcs.slice(0, 4).map((k) => <SkillCard key={k.code} skill={k} errors={e.sentences ? k.errors : undefined} practice={k.practice_available} />)}
            </div>
            {e.goal_kcs.length > 4 && <p className="muted small">và {e.goal_kcs.length - 4} kỹ năng khác trong cùng phần.</p>}
          </div>
        )}
      </Card>

      <Card title={e.corrections ? "Sửa lỗi trong bài" : "Bài viết của bạn"}>
        {e.corrections ? <EssayHighlighter essay={e} onAsk={(q) => { setAsk(q); setChat(true); }} /> : <SentenceMarks essay={e} />}
      </Card>

      <TechPanel title="Điểm DeBERTa và chẩn đoán">
        <div className="grid-2">
          <div>
            <dl className="kv">
              {e.tech.diag?.edits_rebuilt && <><dt>chỉnh sửa</dt><dd>đã dựng lại vị trí tô</dd></>}
              {crits.flatMap((c) => [<dt key={`t${c}`}>{c}</dt>, <dd key={`d${c}`}>{f2(e.tech.scores_raw[c])}</dd>])}
              <dt>ngưỡng mục tiêu</dt><dd>{e.tech.threshold}</dd>
              <dt>sai số (MCRMSE)</dt><dd>±{margin}</dd>
              {e.compare && <><dt>E_p chặng</dt><dd>{f3(e.compare.e_p)}</dd></>}
            </dl>
            {e.tech.cefr && e.analysis.cefr && (
              <div style={{ marginTop: 12 }}>
                <p>CEFR ({e.tech.cefr.model}): hồi quy thứ bậc trên 6 điểm + độ dài câu + MATTR; khoảng = đoạn nấc ngắn nhất có tổng xác suất ≥ 0,8.
                  {e.tech.cefr.test && <> Thử nghiệm (bài ≥ 150 từ, n = {e.tech.cefr.test.n}): đúng nấc {f2(e.tech.cefr.test.exact)}, ±1 nấc {f2(e.tech.cefr.test.within_one)}, trong khoảng {f2(e.tech.cefr.test.within_interval)}, rộng TB {f2(e.tech.cefr.test.mean_width)} nấc; mốc đoán nấc phổ biến {f2(e.tech.cefr.test.baseline_exact)}.</>}</p>
                <CefrProbs probs={e.tech.cefr.probs} low={e.analysis.cefr.low} high={e.analysis.cefr.high} />
              </div>
            )}
            <p style={{ marginTop: 10 }}>Mục tiêu: tiêu chí &lt; ngưỡng (không có thì 2 tiêu chí thấp nhất); kỹ năng mục tiêu: KC thuộc tiêu chí đó có mastery &lt; θ = 0,75.</p>
          </div>
          <div>
            {e.tech.diag ? (
              <>
                <p>Qwen + LoRA sửa từng câu, ERRANT gán KC; {e.tech.diag.n_words} từ, {e.tech.diag.seconds}s. m_k = m_c − α·(lỗi/100 từ)/10, α = {e.tech.diag.alpha}; chỉ KC có precision ≥ {e.tech.diag.min_precision}.</p>
                <table style={{ marginTop: 8 }}>
                  <thead><tr><th>KC</th><th>lỗi</th><th>prec.</th><th>DeBERTa</th><th>sau trộn</th></tr></thead>
                  <tbody>{Object.keys(e.tech.diag.mastery ?? e.tech.diag.counts ?? {}).map((k) => (
                    <tr key={k}><td>{k}</td><td>{e.tech.diag!.counts?.[k] ?? 0}</td><td>{f2(e.tech.diag!.precision?.[k])}</td>
                      <td>{f2(e.tech.diag!.mastery_deberta?.[k])}</td><td>{f2(e.tech.diag!.mastery?.[k])}</td></tr>))}</tbody>
                </table>
              </>
            ) : <p>Không có chẩn đoán Qwen (máy phục vụ chưa bật): mastery ban đầu = (điểm − 1)/4 cho mọi KC cùng tiêu chí.</p>}
          </div>
        </div>
      </TechPanel>
      <ChatDrawer open={chat} onClose={() => setChat(false)} context={{ kind: "essay", essayId: e.id }} ask={ask} onAsked={() => setAsk(null)} />
    </div>
  );
}
