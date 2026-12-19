Máy phục vụ lúc đo: 1 GPU, 1 bản Qwen (Qwen/Qwen3-4B-Instruct-2507, 4-bit: False), qua tunnel; một người dùng tại một thời điểm.

## Năm nhiệm vụ mẫu (chạy qua API)

| Nhiệm vụ | Số lần | Hoàn thành | Request TB | Thời gian TB (s) |
|---|---|---|---|---|
| Viết bài chẩn đoán, xem phân tích | 10 | 100% | 2.0 | 34.18 |
| Làm hết một chặng luyện tập (10 bài) | 10 | 100% | 32.0 | 57.02 |
| Hỏi trợ lý về một lỗi | 10 | 100% | 2.0 | 17.23 |
| Đọc một bài và nộp câu trả lời | 10 | 100% | 3.0 | 0.18 |
| Đóng vai một tình huống đến tóm tắt | 10 | 100% | 5.0 | 21.47 |

## Thời gian phản hồi

| Thao tác | Route | n | Lỗi | Trung vị (s) | p95 (s) | Lớn nhất (s) |
|---|---|---|---|---|---|---|
| Nộp bài viết (chấm điểm + sửa lỗi + chẩn đoán) | POST /api/essays | 10 | 0 | 22.598 | 132.879 | 132.879 |
| Mở bài luyện hiện tại (không dùng mô hình) | GET /api/journey/current | 110 | 0 | 0.01 | 0.025 | 0.063 |
| Nộp bài luyện (sai: kèm lời giải thích của Qwen) | POST /api/journey/submit | 100 | 0 | 0.276 | 16.626 | 29.685 |
| Nộp bài đọc (không dùng mô hình) | POST /api/reading/passages/{rid}/submit | 10 | 0 | 0.018 | 0.03 | 0.03 |
| Kết thúc đóng vai (chấm mục tiêu) | POST /api/roleplay/sessions/{sid}/end | 10 | 0 | 6.362 | 6.986 | 6.986 |
| Một lượt đóng vai (tìm lỗi + trả lời) | POST /api/roleplay/sessions/{sid}/turns | 30 | 0 | 5.336 | 5.958 | 5.977 |
| Trợ lý trả lời một câu hỏi | POST /api/tutor/sessions/{sid}/messages | 10 | 0 | 17.482 | 21.01 | 21.01 |
