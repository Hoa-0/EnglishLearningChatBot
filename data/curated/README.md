# Bài tập chọn tay từ giáo trình

Mỗi file YAML là một danh sách bài tập. Độ khó KHÔNG ghi ở đây: script nạp tính từ `source`
(Bissonnette Book 1–5 → 0,2 / 0,35 / 0,5 / 0,65 / 0,8; College ESL Writers → 0,7; British Council theo cấp).
Kiểm tra bằng `src.bank.textbook.validate_item`.

```yaml
- kc: K5                      # K1..K14, xem config/kc.yaml
  type: fill                  # fill | choose | mcq4 | fix   (order chỉ do script sinh cho K12)
  prompt: "___ animal"        # fill: đúng MỘT chỗ trống "___"; fix: câu sai cần sửa; choose/mcq4: câu hỏi
  options: null               # choose: đúng 2 phương án; mcq4: đúng 4; fill/fix: null
  answer: ["an"]              # fill: danh sách đáp án chấp nhận; choose/mcq4: chuỗi trùng một phương án; fix: câu đúng
  source:
    book: bissonnette         # bissonnette | college_esl_writers | british_council
    volume: 1                 # Bissonnette: số quyển 1–5
    section: "1.5.01 Articles"
    url: "https://human.libretexts.org/..."      # trang có bài tập
    exercise: "EX 2"          # số bài như trong đáp án
    page: 17                  # trang sách in ghi trong đáp án
    item: 1                   # số câu trong bài
    answer_key_url: "https://human.libretexts.org/..."
```

Chấm: `fill`, `choose`, `mcq4` không phân biệt hoa thường; `fix` phân biệt hoa thường (xem `src/bank/grade.py`).
