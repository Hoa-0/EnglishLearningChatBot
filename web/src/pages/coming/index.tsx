// Trang khung cho Giai đoạn 2 (nội dung các kỹ năng dự kiến). Làm xong kỹ năng nào thì thay trang tương ứng.
import { ComingSoon } from "../../components/ComingSoon";

export const Reading = () => (
  <ComingSoon icon="📖" title="Đọc hiểu"
    intro="Bài đọc chọn theo trình độ của bạn, câu hỏi kiểm tra hiểu bài, từ khó bấm vào là xem thẻ từ vựng."
    items={["Bài đọc gắn cấp từ A2 đến B2", "Câu hỏi đã qua kiểm tra tự động trước khi dùng", "Từ khó liên kết sang thẻ từ vựng"]} />
);

export const Talk = () => (
  <ComingSoon icon="💬" title="Giao tiếp"
    intro="Trò chuyện bằng tiếng Anh theo tình huống; lỗi hiện nhẹ bên dưới mà không cắt ngang cuộc nói chuyện."
    items={["Chọn chủ đề và tình huống (đặt bàn, xin việc, hỏi đường…)", "Trợ lý đóng vai ở đúng trình độ của bạn",
      "Cuối phiên: tóm tắt lỗi theo kỹ năng và từ mới", "Trợ lý nhớ ngữ cảnh nhiều lượt"]} />
);
