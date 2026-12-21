# Đánh giá chuyên gia theo 10 nguyên tắc của Nielsen

Ngày 2026-12-21. Dùng thay cho bảng hỏi SUS vì dự án không có người học thật.

**Cách làm.** Một người đánh giá đi qua giao diện web bản dựng hiện tại, chạy trên bản sao `data/demo.db` (hồ sơ mẫu, người học giả lập). Mỗi vấn đề được gắn với một trong 10 nguyên tắc của Nielsen (1994) và chấm mức nặng 0–4:

| Mức | Nghĩa |
|---|---|
| 0 | Không phải vấn đề |
| 1 | Thẩm mỹ |
| 2 | Nhỏ |
| 3 | Lớn, nên sửa trước |
| 4 | Nghiêm trọng |

Duyệt ở hai cỡ màn hình: 1280 × 800 và 390 × 844 (điện thoại).

Các trang đã duyệt:
- trang đầu và chọn hồ sơ;
- Hôm nay;
- Bài đã viết;
- kết quả một bài viết;
- một bài trong chặng luyện tập, nộp đáp án sai, khung trợ lý;
- Giao tiếp (danh sách tình huống);
- một địa chỉ không tồn tại.

Các trang chưa duyệt kỹ: Đọc hiểu, Học từ, Từ điển, Sổ lỗi, Tiến bộ, Kiểm tra đầu vào, trang Trợ lý.

**Giới hạn.** Nielsen khuyến nghị 3–5 người đánh giá độc lập; ở đây chỉ có một, nên danh sách chắc chắn chưa đủ, và mức nặng là ý kiến của một người. Người đánh giá đã biết hệ thống từ trước, nên dễ bỏ sót chỗ khó hiểu với người mới. Kết quả này không thay được việc người học thật dùng thử.

## Vấn đề tìm thấy

| # | Nguyên tắc | Vấn đề | Nơi xảy ra | Mức | Xử lý |
|---|---|---|---|---|---|
| 1 | 4. Nhất quán và theo chuẩn | Menu có cả "Học từ" (luyện thẻ, `/words`) lẫn "Từ vựng" (tra từ điển, `/vocab`). Thẻ kỹ năng "Từ vựng" ở trang Hôm nay lại dẫn tới `/words`. Cùng một tên trỏ hai nơi khác nhau. | Menu bên, trang Hôm nay | 3 | **Đã sửa:** trang tra từ đổi tên thành "Từ điển" (menu, tiêu đề, link quay lại). |
| 2 | 3. Người dùng kiểm soát và tự do | Trên điện thoại, thanh điều hướng dưới chỉ có 3/12 mục (Hôm nay, Hành trình viết, Kỹ năng). Trợ lý, Sổ lỗi, Tiến bộ, Từ điển, Bài đã viết không có lối vào trực tiếp. | Mọi trang, màn hình ≤ 900px | 3 | **Đã sửa:** thanh dưới hiện đủ 12 mục và cuộn ngang được. |
| 3 | 1. Hiển thị trạng thái hệ thống | Chuyển sang trang khác vẫn giữ vị trí cuộn của trang trước. Ví dụ: mở một bài từ "Bài đã viết" thì vào giữa trang kết quả, mất phần tiêu đề và điểm. | Mọi chuyển trang | 2 | **Đã sửa:** về đầu trang mỗi khi đổi địa chỉ. |
| 4 | 9. Giúp nhận biết và khắc phục lỗi | Địa chỉ không tồn tại lặng lẽ đưa về trang giới thiệu, không có thông báo. Người đang học tưởng bị mất hồ sơ. | Mọi địa chỉ sai | 2 | **Đã sửa:** trang "Không có trang này" có nút về Hôm nay. |
| 5 | 4. Nhất quán và theo chuẩn (khả năng truy cập) | Trên điện thoại, công tắc "Chi tiết kỹ thuật" không có tên cho trình đọc màn hình, vì nhãn chữ bị ẩn. | Thanh trên | 2 | **Đã sửa:** thêm `aria-label`. |
| 6 | 5. Phòng tránh lỗi | Bài "sửa lại câu": bấm Nộp khi chưa sửa gì vẫn tính là một lần làm sai và cập nhật mức nắm vững. | Chặng luyện tập, luyện thêm | 2 | **Đã sửa:** ô sửa câu còn nguyên như đề thì hiện ngay dưới ô: "Bạn chưa sửa gì trong câu. Nộp ngay thì bài được tính là chưa đúng." (mọi nơi có bài sửa câu). |
| 7 | 8. Thẩm mỹ và tối giản | Câu hỏi gợi ý "Vì sao câu trả lời của tôi sai?" trả về đúng khối "Bạn trả lời / Đáp án / Quy tắc" đang hiện ngay phía trên, không thêm thông tin. | Khung trợ lý của bài luyện | 2 | **Đã sửa:** khi có máy phục vụ, câu này do Qwen trả lời (lúc đánh giá máy phục vụ tắt nên rơi về câu mẫu). Câu mẫu dự phòng nay chỉ ra chỗ khác nhau, cách nhận ra và một câu tương tự, không lặp lại khối đã hiện. |
| 8 | 2. Khớp với thế giới thực | Phản hồi hiện quy tắc chung của cả kỹ năng. Ví dụ "Câu phức" gộp mệnh đề quan hệ, to-V/V-ing và câu điều kiện, dù lỗi chỉ là thiếu "to". Hệ thống đã có điểm ngữ pháp riêng cho từng bài nhưng chưa dùng ở đây. | Kết quả bài luyện | 2 | **Đã sửa:** bài đã được xếp vào một điểm ngữ pháp đã kiểm thì hiện quy tắc của điểm đó (ví dụ "Động từ thêm -s/-es"); bài chưa phân loại vẫn hiện quy tắc của kỹ năng. |
| 9 | 2. Khớp với thế giới thực | Mức Giao tiếp hiện "30% (Mới bắt đầu)" ở cả ba cấp dù chưa luyện lần nào (đó là giá trị khởi đầu của mô hình). | Giao tiếp | 1 | **Đã sửa:** cấp chưa có phiên nào được chấm hiện "chưa luyện" (trang Giao tiếp và Tiến bộ). |
| 10 | 4. Nhất quán và theo chuẩn | Dòng nguồn của bài luyện đổi từ "Câu lỗi thật của người học — Write & Improve…" thành "Nguồn: kho bài tập" ngay sau khi nộp. | Chặng luyện tập | 1 | **Đã sửa:** kết quả sau khi nộp trả kèm nguồn của bài. |
| 11 | 4. Nhất quán và theo chuẩn | Số thập phân viết lẫn hai kiểu: "trung bình 2.78" và "sai số khoảng ±0,47" trên cùng trang. | Bài đã viết, kết quả bài viết | 1 | **Đã sửa:** điểm cho người học viết bằng dấu phẩy (2,78); phần Chi tiết kỹ thuật giữ dấu chấm. |
| 12 | 4. Nhất quán và theo chuẩn (khả năng truy cập) | Mười nút trên trang Giao tiếp cùng tên "Bắt đầu"; trình đọc màn hình không phân biệt được tình huống. | Giao tiếp | 1 | **Đã sửa:** mỗi nút có tên "Bắt đầu: <tên tình huống>". |
| 13 | 8. Thẩm mỹ và tối giản | Danh sách hồ sơ ở trang đầu hiện cả các hồ sơ do script tạo (`ellipse-…`, `Tester`). Đây là dữ liệu của `demo.db`, không phải lỗi giao diện. | Trang đầu | 1 | **Đã xử lý:** đã xóa 7 hồ sơ thử khỏi `app.db` và tạo lại `demo.db` (chỉ còn Hồ sơ mẫu). |

Tổng: 13 vấn đề. Mức 3: 2. Mức 2: 6. Mức 1: 5. Không có vấn đề mức 4. Đã xử lý cả 13: năm vấn đề trong lần đánh giá đầu, tám vấn đề còn lại sau đó, kiểm lại trên trình duyệt với bản sao `demo.db`.

## Điểm làm tốt

| Nguyên tắc | Ghi nhận |
|---|---|
| 1. Hiển thị trạng thái | Chặng luyện có thanh "Bài 1/10" và chấm tiến độ; có "Đang tải…" khi chờ API; phần do Qwen sinh luôn có nhãn. |
| 2. Khớp với thế giới thực | Điểm và mức nắm vững được diễn đạt bằng lời (Cần luyện / Khá / Tốt). Có câu cảnh báo sai số ±0,47 và nhãn "nhỏ hơn sai số" khi điểm tăng ít. |
| 6. Nhận biết hơn nhớ lại | Câu hỏi gợi ý sẵn trong khung trợ lý; trang Giao tiếp liệt kê việc cần làm của từng tình huống trước khi bắt đầu. |
| 10. Trợ giúp và tài liệu | Trang "Hệ thống hoạt động thế nào?" truy cập được từ mọi trang; dải "Hồ sơ mẫu — người học giả lập" nói rõ dữ liệu nào là thật. |

## Tài liệu tham khảo

Nielsen, J. (1994). Enhancing the explanatory power of usability heuristics. *CHI '94*, 152–158.
