import { useEffect, useState } from "react";
import { Navigate, useNavigate } from "react-router";
import { ApiError, post } from "../api/client";
import { useApi } from "../api/useApi";
import type { EssayResult, Prompts } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { EssayEditor, countWords } from "../components/EssayEditor";
import { ErrorState, Loading } from "../components/States";
import { useAppData } from "../state/app";

const DRAFT = (u: string, kind: string) => `draft:${u}:${kind}`;

// Viết bài: bài đầu tiên (/onboarding/write) hoặc bài kiểm tra cuối chặng (/checkpoint).
export function WriteEssay({ kind }: { kind: "first" | "checkpoint" }) {
  const { meta, me, reloadMe } = useAppData();
  const prompts = useApi<Prompts>("/prompts");
  const nav = useNavigate();
  const [prompt, setPrompt] = useState<string>("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [phase, setPhase] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const [doneId, setDoneId] = useState<number | null>(null);
  const key = me ? DRAFT(me.user, kind) : null;

  useEffect(() => { if (prompts.data && !prompt) setPrompt(prompts.data.suggested); }, [prompts.data, prompt]);
  useEffect(() => { if (key) setText(localStorage.getItem(key) ?? ""); }, [key]);
  useEffect(() => { if (key) localStorage.setItem(key, text); }, [key, text]);

  if (doneId !== null) return <Navigate to={`/essays/${doneId}`} replace />;
  if (!meta || !me) return <Loading />;
  if (kind === "checkpoint" && me.phase !== "checkpoint_due") return <Navigate to="/home" replace />;
  if (kind === "first" && me.phase !== "no_essay") return <Navigate to="/home" replace />;
  if (prompts.error) return <ErrorState message={prompts.error.message} />;
  if (!prompts.data) return <Loading />;

  const ui = meta.ui;
  const n = countWords(text);
  const ok = n >= ui.essay_min_words && n <= ui.essay_hard_max_words && !!prompt;
  const steps = ["Đang chấm điểm sáu tiêu chí…", ...(meta.serve.configured ? ["Đang tìm lỗi theo từng kỹ năng (15–30 giây)…"] : []), "Đang lưu kết quả…"];

  const submit = async () => {
    setBusy(true); setErr(null); setPhase(0);
    const timers = steps.slice(1).map((_, i) => setTimeout(() => setPhase(i + 1), (i + 1) * (meta.serve.configured ? 6000 : 2500)));
    try {
      const r = await post<EssayResult>("/essays", { text, prompt });
      if (key) localStorage.removeItem(key);
      nav(`/essays/${r.id}`, { state: { serveError: r.serve_error } });
      setDoneId(r.id);
      void reloadMe();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e));
      if (e instanceof ApiError && e.status === 409) await reloadMe();
    } finally {
      timers.forEach(clearTimeout); setBusy(false);
    }
  };

  const stageNo = me.stage?.index;
  return (
    <div className="stack-lg">
      <div className="page-head">
        <h1>{kind === "first" ? "Viết bài đầu tiên" : `Bài viết kiểm tra chặng ${stageNo}`}</h1>
        <p>{kind === "first"
          ? "Viết tự nhiên như bình thường. Bài này giúp tìm ra những kỹ năng bạn nên luyện trước — không ai chấm đậu hay rớt."
          : "Bạn vừa xong 10 bài luyện. Viết một đoạn theo đề mới để xem các kỹ năng đã luyện thể hiện thế nào trong bài viết thật."}</p>
      </div>
      <div className="write-grid">
        <Card>
          <div className="stack">
            <div className="prompt-box">
              <div className="spread">
                <span className="topic">{prompt}</span>
                <label className="row small">
                  <span className="muted">Đổi đề</span>
                  <select className="select" value={prompt} onChange={(e) => setPrompt(e.target.value)} disabled={busy}>
                    {prompts.data.prompts.map((p) => <option key={p} value={p}>{p}{p === prompts.data!.suggested ? " (gợi ý)" : ""}</option>)}
                  </select>
                </label>
              </div>
              <span className="instr" lang="en">{prompts.data.instruction}</span>
            </div>
            <EssayEditor value={text} onChange={setText} min={ui.essay_min_words} max={ui.essay_max_words} hardMax={ui.essay_hard_max_words} disabled={busy} />
            {err && <div className="error-box" role="alert">{err}</div>}
            <div className="spread">
              <span className="muted small">Bản nháp được lưu tự động trên máy này.</span>
              <Button variant="primary" size="lg" disabled={!ok || busy} onClick={() => void submit()}>{busy ? "Đang chấm…" : "Nộp bài"}</Button>
            </div>
          </div>
        </Card>
        <div className="stack">
          {busy ? (
            <Card title="Đang xử lý bài viết">
              <ol className="progress-steps" style={{ margin: 0, padding: 0 }}>
                {steps.map((s, i) => <li key={s} className={i < phase ? "done" : i === phase ? "on" : ""}><span className="dot" />{s}</li>)}
              </ol>
            </Card>
          ) : (
            <Card title="Mẹo viết">
              <ul className="tips">
                <li>Câu đầu nêu ý chính của bạn.</li>
                <li>Đưa ra 2–3 lý do, mỗi lý do kèm một ví dụ.</li>
                <li>Dùng từ nối (because, however, for example…) để nối các ý.</li>
                <li>Câu cuối tóm lại ý kiến.</li>
                <li>Đừng dùng công cụ sửa lỗi: hệ thống cần thấy lỗi thật của bạn để chọn bài luyện.</li>
              </ul>
            </Card>
          )}
          {!meta.serve.configured && <div className="note-box">Máy phục vụ chưa bật: bài sẽ được chấm điểm trên máy này, chưa tìm lỗi theo từng câu.</div>}
        </div>
      </div>
    </div>
  );
}
