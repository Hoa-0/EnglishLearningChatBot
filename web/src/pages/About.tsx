import { Link } from "react-router";
import { useApi } from "../api/useApi";
import type { Meta } from "../api/types";
import { AppShell, Logo, TechSwitch } from "../components/AppShell";
import { Card } from "../components/Card";
import { Markdown } from "../components/Markdown";
import { Loading } from "../components/States";
import { TechPanel } from "../components/TechPanel";
import { APP_NAME } from "../theme/brand";
import { useProfile } from "../state/profile";

// Vòng học 5 bước: mỗi bước một mô hình/thuật toán, viết bằng lời cho người học, tên kỹ thuật để ở dòng phụ.
const LOOP = [
  { ico: "✍️", t: "Bạn viết một đoạn văn", d: "150–250 từ theo đề bạn chọn.", tech: "Đề lấy từ tên đề của bộ ELLIPSE" },
  { ico: "📊", t: "Chấm sáu mặt của bài", d: "Mô hình chấm điểm từ 1 đến 5 cho liên kết, cấu trúc câu, từ vựng, cụm từ, ngữ pháp, chính tả.", tech: "DeBERTa huấn luyện trên ELLIPSE, MCRMSE 0,46" },
  { ico: "🔎", t: "Tìm lỗi theo từng kỹ năng", d: "Một mô hình ngôn ngữ sửa từng câu, mỗi chỗ sửa được gán vào một trong 14 kỹ năng.", tech: "Qwen3-4B + LoRA, ERRANT; chỉ khi bật máy phục vụ" },
  { ico: "🧭", t: "Chọn bài luyện đúng chỗ yếu", d: "Mỗi chặng 10 bài ngắn; sau mỗi bài, hệ thống ước lượng lại bạn nắm vững kỹ năng đến đâu.", tech: "KnowLP-G chọn kỹ năng, D-Agent chọn độ khó, BKT cập nhật mức nắm vững" },
  { ico: "🏁", t: "Viết bài kiểm tra", d: "Hết chặng, viết đoạn mới để so điểm trước và sau; chặng sau chọn theo bài mới nhất.", tech: "E_p = mức tăng / khoảng còn có thể tăng ở tiêu chí mục tiêu" },
];

function Body() {
  const { data } = useApi<{ sources_md: string; instruction: string }>("/about");
  const meta = useApi<Meta>("/meta");
  const cefr = meta.data?.analysis.cefr_test ?? null;
  return (
    <div className="stack-lg about">
      <div className="page-head">
        <h1>{APP_NAME} hoạt động thế nào?</h1>
        <p>Mỗi bước dưới đây do một mô hình hoặc thuật toán đảm nhận. Mô hình ngôn ngữ chỉ giải thích; điểm, mức nắm vững và bài luyện do các mô hình được đánh giá riêng quyết định.</p>
      </div>
      <ol className="loop" aria-label="Vòng học">
        {LOOP.map((s, i) => (
          <li key={s.t} className="loop-step">
            <span className="loop-ico" aria-hidden>{s.ico}</span>
            <span className="loop-n">Bước {i + 1}</span>
            <b>{s.t}</b>
            <span className="muted small">{s.d}</span>
            <span className="loop-tech xs">{s.tech}</span>
          </li>
        ))}
      </ol>
      <Card title="Giới hạn cần biết">
        <ul className="limits">
          <li><b>Điểm là ước lượng.</b> Sai số trung bình khoảng ±0,47 điểm mỗi tiêu chí; thay đổi nhỏ giữa hai bài có thể chỉ là dao động.</li>
          <li><b>Lời giải thích của mô hình có thể sai.</b> Khi chấm tay 40 lời giải thích, 62,5% đúng hoàn toàn — vì vậy câu mẫu soạn từ dữ liệu luôn hiện trước, lời mô hình hiện sau và có nhãn riêng.</li>
          <li><b>Không có máy phục vụ thì không tìm lỗi theo câu.</b> Khi đó điểm vẫn được chấm trên máy này và trợ lý dùng câu trả lời mẫu.</li>
          <li><b>Thuật toán chọn bài được đánh giá bằng mô phỏng</b> dùng chính đồ thị kỹ năng của nó, nên kết quả thiên vị thuật toán; chưa có thử nghiệm với người học thật.</li>
          <li><b>Cấp CEFR là ước lượng dạng khoảng</b>, suy ra từ điểm sáu mặt bằng một mô hình huấn luyện trên bài có người chấm (Write &amp; Improve 2024).{cefr && <> Khi thử trên {cefr.n} bài từ 150 từ, cấp thật nằm trong khoảng ước lượng ở {Math.round(cefr.within_interval * 100)}% số bài{cefr.exact !== undefined && <>; đoán trúng đúng nấc ở {Math.round(cefr.exact * 100)}%</>}.</>} Không thay cho bài thi.</li>
        </ul>
      </Card>
      <TechPanel title="Cấu hình đang chạy">
        <p>API FastAPI (<code>server/</code>) bọc lõi Python (<code>src/</code>); giao diện React (<code>web/</code>). Tài liệu API: <a href="/api/docs" style={{ color: "#5FD3C7" }}>/api/docs</a>. Câu hướng dẫn đề: <span className="mono">{data?.instruction}</span></p>
      </TechPanel>
      <Card title="Nguồn dữ liệu và giấy phép">
        {data ? <div className="md-doc"><Markdown text={data.sources_md} headings /></div> : <Loading />}
      </Card>
    </div>
  );
}

export function About() {
  const { name } = useProfile();
  if (name) return <AppShell><Body /></AppShell>;
  return (
    <div className="landing">
      <div className="landing-top"><div className="landing-top-in"><Logo /><div className="row"><TechSwitch /><Link className="link" to="/">Về trang đầu</Link></div></div></div>
      <main className="main" style={{ margin: "0 auto" }}><Body /></main>
    </div>
  );
}
