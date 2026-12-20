import type { ExerciseType } from "../api/types";

// Bài "phần in đậm" (bài từ lỗi của chính người học): đề là cả câu, chỗ cần xét nằm trong **…**; đáp án chỉ là phần đó.
const FOCUS = /\*\*([\s\S]+?)\*\*/g;

export function focusParts(type: ExerciseType, prompt: string): [string, string, string] | null {
  if (type !== "choose" && type !== "fix") return null;
  const found = [...prompt.matchAll(FOCUS)];
  if (found.length !== 1) return null;
  const m = found[0];
  return [prompt.slice(0, m.index), m[1], prompt.slice(m.index! + m[0].length)];
}

// Nội dung ban đầu của ô sửa câu: bài phần in đậm chỉ sửa phần đó, bài thường sửa cả câu.
export function fixStart(type: ExerciseType, prompt: string) {
  return focusParts(type, prompt)?.[1] ?? prompt;
}

export function ExercisePrompt({ type, prompt, small }: { type: ExerciseType; prompt: string; small?: boolean }) {
  const f = focusParts(type, prompt);
  const cls = `ex-prompt${small ? " sm" : ""}`;
  if (f) return <p className={cls} lang="en">{f[0]}<b className="focus">{f[1]}</b>{f[2]}</p>;
  if (type === "choose") return small ? <p className="small">Câu nào viết đúng?</p> : <p className="ex-prompt small-q">Câu nào viết đúng?</p>;
  if (type === "order") return null;
  return <p className={cls} lang="en">{prompt}</p>;
}
