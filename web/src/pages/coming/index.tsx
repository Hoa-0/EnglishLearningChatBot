// Trang khung cho Giai đoạn 2 (nội dung theo .local/ROADMAP.md, P3–P6). Mỗi hạng mục P làm xong sẽ thay trang tương ứng.
import { ComingSoon } from "../../components/ComingSoon";

export const Grammar = () => (
  <ComingSoon icon="📘" title="Ngữ pháp" phase="P4, P6"
    intro="Thẻ ngữ pháp cho từng kỹ năng: quy tắc ngắn, ví dụ đúng và sai, lỗi người Việt hay gặp, và bài luyện ngay bên dưới."
    items={["Thẻ ngữ pháp cho 14 kỹ năng viết, đã kiểm tay", "Nguyên nhân thường gặp với người Việt (không chia động từ, không có mạo từ…)",
      "Bài tập cùng kỹ năng lấy từ kho bài thật", "Mở rộng sang các điểm ngữ pháp A2–B2 khác"]} />
);

export const Vocab = () => (
  <ComingSoon icon="🔤" title="Từ vựng" phase="P4, P6"
    intro="Học từ theo chủ đề và trình độ, ôn lại đúng lúc sắp quên."
    items={["Danh sách từ thông dụng NGSL kèm cấp độ và câu ví dụ", "Nghĩa tiếng Việt (bản máy dịch được gắn nhãn và kiểm tay)",
      "Bài điền từ lấy câu từ bài đọc thật", "Lịch ôn ngắt quãng (thẻ Leitner)"]} />
);

export const Reading = () => (
  <ComingSoon icon="📖" title="Đọc hiểu" phase="P6"
    intro="Bài đọc chọn theo trình độ của bạn, câu hỏi kiểm tra hiểu bài, từ khó bấm vào là xem thẻ từ vựng."
    items={["Bài đọc gắn cấp từ A2 đến B2", "Câu hỏi đã qua kiểm tra tự động trước khi dùng", "Từ khó liên kết sang thẻ từ vựng"]} />
);

export const Talk = () => (
  <ComingSoon icon="💬" title="Giao tiếp" phase="P3, P6"
    intro="Trò chuyện bằng tiếng Anh theo tình huống; lỗi hiện nhẹ bên dưới mà không cắt ngang cuộc nói chuyện."
    items={["Chọn chủ đề và tình huống (đặt bàn, xin việc, hỏi đường…)", "Trợ lý đóng vai ở đúng trình độ của bạn",
      "Cuối phiên: tóm tắt lỗi theo kỹ năng và từ mới", "Trợ lý nhớ ngữ cảnh nhiều lượt"]} />
);

export const Mistakes = () => (
  <ComingSoon icon="📝" title="Sổ lỗi" phase="P5"
    intro="Mọi lỗi của bạn ở một chỗ: trong bài viết, bài luyện và hội thoại, xem lại theo kỹ năng và theo thời gian."
    items={["Gộp lỗi từ bài viết, bài luyện làm sai và hội thoại", "Lọc theo kỹ năng, xem câu gốc và bản sửa", "Luyện lại đúng lỗi mình hay mắc"]} />
);

export const Progress = () => (
  <ComingSoon icon="📈" title="Tiến bộ" phase="P5"
    intro="Theo dõi điểm qua các bài viết, số lỗi trên 100 từ và mức nắm vững từng kỹ năng theo thời gian."
    items={["Biểu đồ điểm có dải sai số để không nhầm dao động ngẫu nhiên là tiến bộ", "Số lỗi trên 100 từ qua từng bài",
      "Lịch sử mức nắm vững từng kỹ năng"]} />
);

export const Placement = () => (
  <ComingSoon icon="🧩" title="Kiểm tra đầu vào" phase="P5"
    intro="Một bài kiểm tra ngắn 15–20 câu, tự điều chỉnh độ khó, để biết trình độ từng kỹ năng ngay từ đầu."
    items={["Ngữ pháp, từ vựng và đọc hiểu", "Đúng thì khó hơn, sai thì dễ hơn", "Kết quả dùng để chọn bài phù hợp"]} />
);
