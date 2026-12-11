import type { EssayResult } from "../api/types";
import { EditChip } from "./EditChip";

// Bài viết theo từng câu; câu có lỗi được đánh dấu (viền theo nhóm tiêu chí), chỉnh sửa liệt kê dưới câu.
// Dùng khi bài không có vị trí tô từng chữ (không có chẩn đoán theo câu).
export function SentenceMarks({ essay }: { essay: EssayResult }) {
  if (!essay.sentences) {
    return (
      <div className="stack">
        <p className="essay-text" style={{ whiteSpace: "pre-wrap", fontSize: 17, lineHeight: 1.75 }}>{essay.text}</p>
        <div className="note-box">Bật máy phục vụ (notebooks/model_serve.ipynb) để thấy lỗi ngay trong bài. Hiện kết quả chỉ dựa trên điểm sáu tiêu chí.</div>
      </div>
    );
  }
  const n = essay.sentences.reduce((a, s) => a + s.edits.length, 0);
  return (
    <div className="essay-body">
      <p className="muted small">{n === 0 ? "Không tìm thấy lỗi nào thuộc 14 kỹ năng." : `${n} chỗ cần sửa trong ${essay.sentences.filter((s) => s.edits.length).length} câu.`}</p>
      {essay.sentences.map((s, i) => (
        <div key={i} className={`sent ${s.edits.length ? "has" : ""}`}
          style={s.edits.length ? ({ "--sc": `var(--c-${s.edits[0].criterion})` } as React.CSSProperties) : undefined}>
          {s.text}
          {s.edits.length > 0 && <div className="edits">{s.edits.map((e, j) => <EditChip key={j} edit={e} />)}</div>}
        </div>
      ))}
    </div>
  );
}
