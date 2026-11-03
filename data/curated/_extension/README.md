# College ESL Writers (chưa nạp vào kho)

Script `build_textbook_bank.py` chỉ đọc file YAML ở thư mục `data/curated/`, không đọc thư mục này.

Nội dung:
- `college_esl_writers.yaml`: 25 bài dạng `choose` lấy từ cặp câu sai/đúng ở mục 2.2–2.4 và 8.2–8.3: 20 bài K9 (câu cụt, câu dính, comma splice), 3 bài K10, 2 bài K2.
- `model_paragraphs_cew.yaml`: 1 đoạn mẫu (Essay #5, body paragraph 1).

Sách không có answer key. Muốn nạp các bài này vào kho:
1. Kiểm tra bằng `validate_item` và `grade` (`src/bank/`).
2. Chuyển file lên `data/curated/`.
3. Chạy lại `build_textbook_bank.py` và `load_bank.py`. Lệnh nạp chỉ chạy được khi bảng `attempt` còn trống.
