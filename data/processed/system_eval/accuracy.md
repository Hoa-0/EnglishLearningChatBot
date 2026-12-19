| Khía cạnh | Chỉ số | Giá trị | Mốc so sánh | n | Dữ liệu | Ghi chú |
|---|---|---|---|---|---|---|
| Sửa lỗi (Qwen + LoRA) | F0.5 sửa lỗi (ERRANT) | 0.540 | — | — | W&I dev | mốc không sửa gì: F0.5 = 0 |
| Sửa lỗi (Qwen + LoRA) | Precision / Recall | 0.580 | — | — | W&I dev | recall 0.424 |
| Sửa lỗi (Qwen + LoRA) | F0.5 phát hiện lỗi (đúng vị trí) | 0.656 | — | — | W&I dev |  |
| Gán KC cho lỗi | Precision trung bình theo KC (so nhãn vàng) | 0.612 | — | 11 | W&I dev | thấp nhất K7 0.37, cao nhất K1 0.78 |
| Gán KC cho lỗi | Nhãn KC đúng (kiểm tay 100 chỉnh sửa) | 0.790 | — | 100 | W&I dev, chỉnh sửa của Qwen | chỉnh sửa hợp lệ 89% |
| Chấm điểm (DeBERTa) | MCRMSE 6 tiêu chí, 200 từ đầu (thấp hơn là tốt) | 0.467 | 0.651 | — | ELLIPSE test |  |
| Ước lượng cấp CEFR | Đúng cấp | 0.454 | 0.353 | 388 | tập test CEFR |  |
| Ước lượng cấp CEFR | Lệch tối đa một nấc | 0.910 | 0.771 | 388 | tập test CEFR |  |
| Truy xuất kho tri thức | recall@3 | 0.900 | — | 50 | 50 câu hỏi tự soạn | grammar 0.93, vocab_en_vi 1.00, vocab_vi_en 0.70 |
| Kiểm tra đầu vào | Mức khớp với cấp viết | — | — | — | — | không đo được: cần người học thật làm cả bài kiểm tra đầu vào và bài viết |
| Nội dung sinh / phân loại (kiểm tay) | Câu hỏi đọc hiểu hợp lệ (lần đầu) | 0.837 | — | 49 | mẫu ngẫu nhiên |  |
| Nội dung sinh / phân loại (kiểm tay) | Câu hỏi đọc hiểu hợp lệ (sau khi sửa) | 0.940 | — | 50 | mẫu ngẫu nhiên |  |
| Nội dung sinh / phân loại (kiểm tay) | Bài điền từ hợp lệ (lần đầu) | 0.800 | — | 50 | mẫu ngẫu nhiên |  |
| Nội dung sinh / phân loại (kiểm tay) | Bài điền từ hợp lệ (sau khi sửa) | 0.860 | — | 50 | mẫu ngẫu nhiên |  |
| Nội dung sinh / phân loại (kiểm tay) | Bài đúng điểm ngữ pháp (lần đầu) | 0.800 | — | 100 | mẫu ngẫu nhiên |  |
| Nội dung sinh / phân loại (kiểm tay) | Bài đúng điểm ngữ pháp (sau khi sửa) | 0.900 | — | 100 | mẫu ngẫu nhiên |  |
| Nội dung sinh / phân loại (kiểm tay) | Bài từ lỗi cá nhân hợp lệ (dạng phần in đậm) | 0.840 | — | 50 | W&I, chỉnh sửa Qwen |  |
| Thực hành hội thoại | Tìm thấy lỗi cài sẵn | 0.917 | — | 36 | 10 kịch bản tự soạn |  |
| Thực hành hội thoại | Chấm mục tiêu khớp nhãn | 0.903 | — | 31 | 10 hội thoại tự soạn (v2) | chấm đạt sai 1 |
| Giải thích lỗi | Lời giải thích đúng (chấm tay) | 0.625 | — | 40 | 40 bài luyện |  |
