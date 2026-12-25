import { useState } from "react";
import { useNavigate } from "react-router";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import type { Meta, Phase, StageStep, StageSummary } from "../api/types";
import { critLabel } from "../state/app";
import { Button } from "./Button";
import { dec1 } from "./format";
import { Pill } from "./Pill";

const TYPE = { choose: "Chọn câu đúng", mcq4: "Chọn đáp án", fill: "Điền từ", fix: "Sửa câu", order: "Sắp xếp câu" } as Record<string, string>;
const NODE = 64, GAP = 86, AMP = 92;

type NodeState = "right" | "wrong" | "current" | "locked" | "checkpoint" | "checkpoint-current" | "checkpoint-done";

function levelOf(p: number, meta: Meta | null) {
  const bands = meta?.ui.mastery_bands ?? [0.4, 0.625, 0.75];
  const labels = meta?.ui.mastery_labels ?? ["", "", "", ""];
  const i = bands.filter((b) => p >= b).length;
  return labels[i];
}

// Thu gọn một chặng đã xong: kỹ năng đã luyện, số câu đúng, điểm bài kiểm tra trước → sau ở tiêu chí mục tiêu.
export function StageHeader({ st, meta, onOpen }: { st: StageSummary; meta: Meta | null; onOpen?: () => void }) {
  const right = st.steps.filter((s) => s.correct).length;
  const skills = [...new Set(st.steps.map((s) => s.label))];
  return (
    <button className="stage-done" onClick={onOpen} aria-label={`Chặng ${st.index}, đã xong. Mở để xem lại`}>
      <span className="stage-badge" aria-hidden>✓</span>
      <span className="stage-done-main">
        <b>Chặng {st.index}</b>
        <span className="muted small">{skills.slice(0, 3).join(", ")}{skills.length > 3 ? ` và ${skills.length - 3} kỹ năng khác` : ""}</span>
      </span>
      <span className="stage-done-side">
        <Pill tone="gray">{right}/{st.steps.length} câu đúng</Pill>
        {st.checkpoint && (() => {
          const cp = st.checkpoint!;
          const gs = st.goal_criteria;
          const rows = gs.length <= 2 ? gs.map((c) => ({ label: critLabel(meta, c), b: cp.before[c], a: cp.after[c] }))
            : [{ label: `Trung bình ${gs.length} tiêu chí mục tiêu`, b: gs.reduce((x, c) => x + cp.before[c], 0) / gs.length, a: gs.reduce((x, c) => x + cp.after[c], 0) / gs.length }];
          return rows.map((r) => {
            const d = r.a - r.b;
            return <span key={r.label} className="small num">{r.label} {dec1(r.b)} → <b>{dec1(r.a)}</b> <span className={`delta ${d > 0.005 ? "up" : d < -0.005 ? "down" : "flat"}`}>{d > 0.005 ? "▲" : d < -0.005 ? "▼" : ""}</span></span>;
          });
        })()}
      </span>
    </button>
  );
}

function StepDetail({ s, meta, onClose }: { s: StageStep; meta: Meta | null; onClose: () => void }) {
  return (
    <motion.div className="step-pop" role="dialog" aria-label={`Bài ${s.step}`} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 8 }}>
      <div className="spread"><b>Bài {s.step}: {s.label}</b><button className="btn quiet sm" onClick={onClose} aria-label="Đóng">✕</button></div>
      <div className="row small">
        <Pill tone={s.correct ? "teal" : "red"}>{s.correct ? "Đúng" : "Chưa đúng"}</Pill>
        <span className="muted">{TYPE[s.type] ?? s.type}</span>
        {s.hinted && <Pill tone="orange">đã dùng gợi ý</Pill>}
      </div>
      <p className="small">Mức nắm vững: {levelOf(s.before, meta)} → <b>{levelOf(s.after, meta)}</b></p>
    </motion.div>
  );
}

// Chặng đang học: chuỗi nút tròn uốn lượn (độ lệch ngang theo hình sin), mốc cam "Bài viết kiểm tra" ở cuối.
export function StageTrail({ st, phase, meta }: { st: StageSummary; phase: Phase; meta: Meta | null }) {
  const nav = useNavigate();
  const reduce = useReducedMotion();
  const [open, setOpen] = useState<number | null>(null);
  const done = st.steps.length;
  const finished = st.status === "done";
  const k = finished ? done : st.k;
  const nodes: { state: NodeState; step?: StageStep; n: number }[] = [];
  for (let i = 0; i < k; i++) {
    const s = st.steps[i];
    nodes.push({ n: i + 1, step: s, state: s ? (s.correct ? "right" : "wrong") : i === done && !finished ? "current" : "locked" });
  }
  nodes.push({ n: k + 1, state: st.checkpoint ? "checkpoint-done" : phase === "checkpoint_due" && finished ? "checkpoint-current" : "checkpoint" });
  const x = (i: number) => Math.sin(i * 0.9) * AMP;
  const h = nodes.length * GAP;
  let progress = 0;
  for (let i = 1; i <= Math.min(done, nodes.length - 1); i++) progress += Math.hypot(x(i) - x(i - 1), GAP);
  const path = nodes.map((_, i) => `${i === 0 ? "M" : "L"} ${x(i)} ${i * GAP + NODE / 2}`).join(" ");
  return (
    <div className="trail" style={{ height: h + 20 }}>
      <svg className="trail-line" width={AMP * 2 + NODE} height={h} viewBox={`${-AMP - NODE / 2} 0 ${AMP * 2 + NODE} ${h}`} aria-hidden>
        <path d={path} fill="none" stroke="#C4E5E1" strokeWidth={10} strokeLinecap="round" strokeLinejoin="round" />
        <path d={path} fill="none" stroke="#0F8F86" strokeWidth={10} strokeLinecap="round" strokeLinejoin="round"
          strokeDasharray={`${progress} 99999`} />
      </svg>
      {nodes.map((nd, i) => {
        const left = `calc(50% + ${x(i)}px - ${NODE / 2}px)`;
        const top = i * GAP;
        const isCp = nd.state.startsWith("checkpoint");
        const label = isCp ? "Bài viết kiểm tra" : nd.step ? `Bài ${nd.n}: ${nd.step.label}, ${nd.step.correct ? "đúng" : "chưa đúng"}` : nd.state === "current" ? `Bài ${nd.n}: làm ngay` : `Bài ${nd.n}: chưa mở`;
        const onClick = nd.state === "current" ? () => nav("/practice")
          : nd.state === "checkpoint-current" ? () => nav("/checkpoint")
          : nd.state === "checkpoint-done" && st.checkpoint ? () => nav(`/essays/${st.checkpoint!.essay_id}`)
          : nd.step ? () => setOpen(open === i ? null : i) : undefined;
        return (
          <div key={i} className="trail-slot" style={{ left, top }}>
            <button className={`node ${nd.state}`} onClick={onClick} disabled={!onClick} aria-label={label} title={label}>
              {(nd.state === "current" || nd.state === "checkpoint-current") && !reduce && (
                <motion.span className="breath" animate={{ scale: [1, 1.18, 1], opacity: [0.55, 0, 0.55] }} transition={{ duration: 2.2, repeat: Infinity, ease: "easeInOut" }} />
              )}
              <span aria-hidden>{nd.state === "right" ? "✓" : nd.state === "wrong" ? "✗" : nd.state === "current" ? "▶" : isCp ? "✎" : nd.n}</span>
            </button>
            {nd.state === "current" && <span className="node-tag">Học tiếp</span>}
            {isCp && <span className="node-tag orange">Bài viết kiểm tra</span>}
            <AnimatePresence>{open === i && nd.step && <StepDetail s={nd.step} meta={meta} onClose={() => setOpen(null)} />}</AnimatePresence>
          </div>
        );
      })}
    </div>
  );
}

export function StageMap({ stages, phase, meta, onStart, starting }:
  { stages: StageSummary[]; phase: Phase; meta: Meta | null; onStart: () => void; starting: boolean }) {
  const [expanded, setExpanded] = useState<number | null>(null);
  const last = stages[stages.length - 1];
  const showTrail = last && (last.status === "active" || phase === "checkpoint_due");
  const finished = showTrail ? stages.slice(0, -1) : stages;
  const right = last ? last.steps.filter((s) => s.correct).length : 0;
  return (
    <div className="stage-map">
      {finished.map((st) => (
        <div key={st.path_id} className="stack" style={{ gap: 0 }}>
          <StageHeader st={st} meta={meta} onOpen={() => setExpanded(expanded === st.index ? null : st.index)} />
          <AnimatePresence initial={false}>
            {expanded === st.index && (
              <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} style={{ overflow: "hidden" }}>
                <StageTrail st={st} phase={phase} meta={meta} />
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      ))}
      {showTrail && (
        <section className="stage-current">
          <div className="stage-band">
            <div>
              <div className="stage-band-title">Chặng {last.index}</div>
              <div className="stage-band-sub">{last.goal_skills.map((s) => s.label).join(", ") || "Luyện theo kỹ năng yếu"}</div>
            </div>
            <div className="stage-band-count num">{last.steps.length}/{last.k}{last.steps.length ? <span>, {right} đúng</span> : null}</div>
          </div>
          <StageTrail st={last} phase={phase} meta={meta} />
        </section>
      )}
      {phase === "ready" && stages.length > 0 && (
        <section className="stage-next">
          <div>
            <h3>Chặng {stages.length + 1} đã mở</h3>
            <p className="muted">Kỹ năng của chặng mới được chọn theo bài viết kiểm tra vừa rồi.</p>
          </div>
          <Button variant="primary" size="lg" onClick={onStart} disabled={starting}>{starting ? "Đang chọn bài…" : `Bắt đầu chặng ${stages.length + 1}`}</Button>
        </section>
      )}
      {phase !== "ready" && (
        <div className="stage-locked" aria-label="Chặng sau, chưa mở">
          <span aria-hidden>🔒</span><b>Chặng {stages.length + 1}</b><span className="muted small">Mở sau bài viết kiểm tra</span>
        </div>
      )}
    </div>
  );
}
