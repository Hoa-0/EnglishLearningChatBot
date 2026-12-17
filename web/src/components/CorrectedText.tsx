import { useState } from "react";

// Bản đã sửa (áp các chỉnh sửa đã chấp nhận): chép hoặc tải về.
export function CorrectedText({ essayId, text, accepted }: { essayId: number; text: string; accepted: number }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1800); } catch { /* trình duyệt chặn */ }
  };
  const download = () => {
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url; a.download = `bai-viet-${essayId}.txt`; a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <section className="card">
      <div className="card-title">
        <h3>Bản đã sửa</h3>
        <div className="row">
          <button className="btn sm ghost" onClick={() => void copy()}>{copied ? "Đã chép" : "Chép"}</button>
          <button className="btn sm ghost" onClick={download}>Tải về .txt</button>
        </div>
      </div>
      <p className="muted xs" style={{ marginBottom: 8 }}>{accepted ? `Đã áp ${accepted} chỉnh sửa bạn chấp nhận.` : "Chưa chấp nhận chỉnh sửa nào: đây là bài gốc."}</p>
      <p className="corrected" lang="en">{text}</p>
    </section>
  );
}
