# Luyện tiếng Anh: DeBERTa + KnowLP

Đồ án: nền tảng chatbot hỗ trợ học tiếng Anh.

Mỗi vòng học gồm năm bước:

1. **Viết.** Người học viết một bài 150–250 từ theo đề cho sẵn.
2. **Chấm.** DeBERTa-v3 chấm bài theo 6 tiêu chí của ELLIPSE (liên kết, cấu trúc câu, từ vựng, cụm từ, ngữ pháp, quy ước viết), thang 1–5.
3. **Chẩn đoán.** Điểm tiêu chí được đổi thành mức nắm vững (mastery) của **14 điểm kiến thức (KC)**. Nếu có máy phục vụ, Qwen3-4B (LoRA) sửa câu và ERRANT gán lỗi theo từng KC để chỉnh mastery chi tiết hơn.
4. **Lộ trình.** Planner KnowLP chọn 10 bài tập trên đồ thị KC. Đồ thị có hai loại cạnh: tiên quyết và tương đồng. Ba tác tử phân việc: P chọn KC, S chọn nhánh vòng khi người học bị tắc, D chọn bài vừa sức. Sau mỗi bài, BKT cập nhật mastery.
5. **Viết lại.** Người học viết bài mới, hệ thống chấm lại và đo tiến bộ bằng E_p.

## Thành phần chính

| Thành phần | Nội dung |
|---|---|
| Chấm điểm | DeBERTa-v3-base, huấn luyện trên ELLIPSE. MCRMSE eval 0,458; mốc đoán trung bình là 0,651. |
| Đồ thị KC | 14 KC gắn cấp CEFR, gồm 9 cạnh tiên quyết và 6 cặp tương đồng (`config/kc.yaml`, `config/edges.yaml`). |
| Kho bài tập | Bài sửa lỗi sinh từ M2 của W&I+LOCNESS và FCE (qua ERRANT); bài giáo trình từ Bissonnette (CC BY-NC) và British Council. |
| Planner | KnowLP theo luật (P/S/D-Agent) và KnowLP-G theo lợi ích kỳ vọng (mặc định: `planner.policy: knowlp_g`). |
| Mô phỏng | Người học giả lập với BKT; so sánh chính sách ngẫu nhiên, thứ tự cố định, KnowLP, KnowLP-G và PPO. |
| Chẩn đoán lỗi | Qwen3-4B-Instruct + LoRA sửa câu. Trên W&I dev: F0.5 0,540 ở mức sửa, 0,656 ở mức phát hiện. |
| Phân tích bài viết | Ước lượng CEFR dạng khoảng (hồi quy thứ bậc trên điểm DeBERTa, huấn luyện bằng nhãn người chấm W&I 2024), mô tả chất lượng từng mặt, thống kê, tóm tắt lỗi, giải thích từng lỗi, luyện thêm theo kỹ năng. |
| Kho tri thức | Thẻ ngữ pháp cho 14 KC (người dùng kiểm tay), 2.809 từ NGSL có cấp CEFR-J và nghĩa tiếng Việt (Qwen dịch, gắn nhãn), 567 bài đọc OneStopEnglish A2–B2; tìm kiếm BM25 tự viết (gõ tiếng Việt có/không dấu hoặc tiếng Anh). |
| Giao diện | Ứng dụng web React (TypeScript, Vite) gọi API FastAPI: viết bài → kết quả chẩn đoán → hành trình luyện theo chặng (10 bài + bài viết kiểm tra) → trợ lý giải thích đa lượt (khung bên cạnh bài viết, bài luyện và trang Trợ lý nhiều phiên); trang Ngữ pháp và Từ vựng có tìm kiếm; chế độ chi tiết kỹ thuật cho lúc bảo vệ; khung cho các kỹ năng sắp có (đọc hiểu, giao tiếp). |

## Cấu trúc thư mục

```
server/                    API FastAPI bọc phần lõi (main.py, deps.py, routers/)
web/                       giao diện React + TypeScript (Vite); bản build ở web/dist do FastAPI phục vụ
config/
  settings.yaml            mọi tham số: θ, τ, BKT, planner, mô phỏng, RL, chẩn đoán, máy phục vụ
  kc.yaml                  14 KC (mã, tên, tiêu chí, cấp CEFR, nhãn ERRANT, nguyên nhân lỗi, ví dụ giải thích)
  analysis.yaml            câu mô tả mức điểm từng tiêu chí, chú giải số thống kê
  edges.yaml               cạnh tiên quyết và cặp tương đồng
src/
  config.py, db.py         đọc cấu hình; lược đồ SQLite
  kc/graph.py              SkillGraph: đồ thị tiên quyết + tương đồng
  scoring/                 DeBERTa score(text); điểm tiêu chí -> mastery
  bank/                    đọc M2, sinh bài ERRANT và bài giáo trình, chấm đáp án
  bkt/                     cập nhật BKT, lưu kết quả làm bài
  planner/                 chọn mục tiêu, P/S/D-Agent, KnowLP-G, phiên học, chỉ số E_p
  diagnosis/               gán lỗi theo KC bằng ERRANT, đánh giá GEC, client gọi máy phục vụ
  analysis/                thống kê bài viết, điểm mạnh/yếu, tóm tắt lỗi; mô hình ước lượng CEFR
  chat/                    trợ lý: ngữ cảnh, câu mẫu, Qwen (bot.py), giải tham chiếu (refs.py), ý định (intent.py),
                           căn cứ từ kho tri thức (grounding.py), luồng trả lời chung (tutor.py), lưu tin/phiên/trí nhớ
  drill.py                 luyện thêm theo kỹ năng (ngoài chặng)
  personal/                cá nhân hóa: lịch sử mastery, sổ lỗi, bài từ lỗi cá nhân, lịch ôn Leitner, bài kiểm tra
                           đầu vào và lượt ôn (quiz.py), cấp theo kỹ năng
  clock.py                 đồng hồ dùng chung (đặt được giờ giả cho test và hồ sơ mẫu nhiều ngày)
  kb/                      kho tri thức: đọc nguồn (xlsx bằng thư viện chuẩn), thẻ ngữ pháp, bảng kb_item/vocab, BM25
  reading/                 đọc hiểu: cắt bài, sinh + kiểm câu hỏi bằng Qwen, nạp câu hỏi, BKT kỹ năng đọc, từ khó
  grammar/                 điểm ngữ pháp: định nghĩa, phân loại bài theo luật, thống kê, việc nên làm hôm nay
  vocab/                   học từ vựng: nhóm theo cấp, câu ví dụ từ bài đọc, bài chọn nghĩa/điền từ, thẻ Leitner theo từ
  sim/                     người học giả lập và bộ chạy mô phỏng
  rl/                      môi trường Gymnasium cho PPO
scripts/                   các bước xử lý dữ liệu, chạy thí nghiệm, công cụ dòng lệnh
notebooks/
  model_deberta_final.ipynb   huấn luyện DeBERTa (Colab)
  qwen-gec-lora.ipynb         huấn luyện Qwen sửa câu bằng LoRA (Kaggle/Colab, 1–2 GPU)
  model_serve.ipynb           API FastAPI phục vụ cả DeBERTa và Qwen (/score, /correct)
tests/                     pytest
data/
  raw/                     dữ liệu gốc: W&I+LOCNESS, FCE, ELLIPSE, giáo trình (HTML, PDF)
  curated/                 bài chọn tay từ giáo trình (YAML); grammar_cards.yaml (thẻ ngữ pháp), kb_eval_questions.yaml (50 câu đánh giá tìm kiếm)
  processed/               kho bài tập, dữ liệu GEC, kết quả các thí nghiệm
  app.db                   KHÔNG có trên git, dựng lại bằng init_db.py + load_bank.py
models/                    deberta_final/, qwen_gec_kaggle/ (adapter LoRA), ppo*/ (file lớn lưu bằng Git LFS)
SOURCES.md                 nguồn dữ liệu, giấy phép, ngày tải


## Cài đặt (Windows, PowerShell)

Đã thử với Python 3.13. Repo dùng Git LFS cho mô hình và file dữ liệu lớn (khoảng 1,1 GB), và có đường dẫn dài trong `data/raw/textbooks/`:

```powershell
git lfs install
git clone -c core.longpaths=true https://github.com/Hoa-0/EnglishLearningChatBot.git
cd EnglishLearningChatBot
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
python -m spacy download en_core_web_sm      # ERRANT và spaCy cần
```

Kiểm tra cài đặt:

```powershell
pytest
```

Phần lớn test không cần dữ liệu. Test chấm điểm sẽ tự bỏ qua nếu chưa có `models/deberta_final`.

## Tạo DB từ dữ liệu có sẵn (cách nhanh)

Repo đã có dữ liệu gốc, kho bài tập đã sinh (`data/processed/exercises_*.jsonl`) và các mô hình. Chỉ cần tạo DB:

```powershell
python scripts/init_db.py      # tạo data/app.db, nạp 14 KC và đồ thị
python scripts/load_bank.py    # nạp kho bài tập vào bảng exercise (~3 phút)
python scripts/build_kb.py     # thẻ ngữ pháp, từ vựng, bài đọc, câu ví dụ, câu hỏi đọc hiểu (~1 phút)
pytest
```

Sau đó build giao diện và chạy ứng dụng như mục [Chạy ứng dụng](#chạy-ứng-dụng). Muốn có hồ sơ mẫu cho buổi demo, tạo thêm `data/demo.db` theo mục [Hồ sơ mẫu cho demo](#hồ-sơ-mẫu-cho-demo).

## Dựng lại dữ liệu và mô hình từ đầu

Chỉ cần khi muốn sinh lại kho bài hoặc huấn luyện lại mô hình. Chạy mọi lệnh từ thư mục project.

> `data/curated/` đã được soát và sửa tay, kể cả nhãn KC. Đừng chạy lại `extract_model_paragraphs.py`: script này ghi đè `data/curated/model_paragraphs.yaml`. `fetch_bissonnette.py` thì bỏ qua các trang đã có, nên không cần chạy lại.

**1. Dữ liệu gốc** đã có trong `data/raw/`. W&I 2024 và NUCLE không nằm trong repo; NUCLE không dùng, W&I 2024 chỉ dùng để huấn luyện mô hình ước lượng CEFR (bước 6). Kiểm tra:

```powershell
python scripts/check_data.py
```

**2. Tạo DB và nạp đồ thị KC:**

```powershell
python scripts/init_db.py
```

**3. Dựng kho bài tập:**

```powershell
python scripts/build_errant_bank.py          # bài sửa lỗi từ M2 của W&I và FCE
python scripts/fetch_bissonnette.py          # tải trang giáo trình Bissonnette
# extract_model_paragraphs.py: KHÔNG chạy lại (ghi đè data/curated/model_paragraphs.yaml đã sửa tay)
python scripts/build_textbook_bank.py        # bài giáo trình từ data/curated/*.yaml
python scripts/load_bank.py                  # nạp toàn bộ vào bảng exercise của data/app.db
```

**4. Mô hình chấm điểm DeBERTa.** Chạy `notebooks/model_deberta_final.ipynb` trên Colab, chép thư mục kết quả về `models/deberta_final/`, rồi kiểm tra tái lập:

```powershell
python scripts/eval_deberta.py
```

**5. Mô hình sửa câu Qwen (tùy chọn):**

```powershell
python scripts/build_gec_pairs.py            # data/processed/gec/train.jsonl, dev.jsonl
```

- Tải hai file đó lên Kaggle hoặc Drive **riêng tư**, rồi chạy `notebooks/qwen-gec-lora.ipynb`.
- Chép thư mục kết quả về `models/qwen_gec_kaggle/`.
- Chấm mô hình và ghi precision theo KC (file này dùng khi chẩn đoán):

```powershell
python scripts/eval_gec.py --pred data/processed/gec/dev_pred.jsonl --detection
```

**6. Mô hình ước lượng CEFR (tùy chọn).** Cần W&I 2024 trong `data/raw/write-and-improve-corpus-2024-v2/`. Chấm DeBERTa trên máy các bài có nhãn người chấm (khoảng 3.400 bài, vài giờ trên CPU; chạy lại thì tiếp tục chỗ dở), rồi huấn luyện:

```powershell
python scripts/score_wi2024.py       # đệm data/processed/cefr/scores.csv
python scripts/train_cefr.py         # models/cefr/cefr_v1.json, báo cáo data/processed/cefr/report.json
```

Mô hình và đặc trưng dẫn xuất từ dữ liệu Cambridge nên không đưa lên git. Thiếu mô hình thì trang kết quả không hiện mục CEFR.

**7. Kho tri thức** (trang Ngữ pháp, Từ vựng). Tải nguồn mở (NGSL 1.2, CEFR-J, OneStopEnglish; giấy phép trong `SOURCES.md`) rồi nạp vào DB:

```powershell
python scripts/fetch_kb_sources.py   # data/raw/kb/ (bỏ qua file đã có)
python scripts/build_kb.py           # ghi đè bảng kb_item, vocab; --db để nạp vào bản sao
```

`build_kb.py` cũng dựng câu ví dụ cho bài từ vựng và nạp câu hỏi đọc hiểu đã sinh sẵn (`data/processed/reading/questions.jsonl`). Sinh câu hỏi mới cần máy phục vụ, xem mục [Đọc hiểu](#đọc-hiểu).

## Chạy ứng dụng

Cần Node.js (đã thử Node 26, npm 11) để build giao diện **một lần**:

```powershell
cd web; npm install; npm run build; cd ..
```

Sau đó chạy bằng một lệnh rồi mở `http://127.0.0.1:8000`:

```powershell
python scripts/serve_web.py                     # DB theo TLCN_DB, mặc định data/app.db
python scripts/serve_web.py --db data/demo.db   # hồ sơ mẫu cho buổi demo
```

- Không có đăng nhập: người dùng chọn hoặc tạo hồ sơ (tên) ở trang đầu; tên lưu trong trình duyệt và gửi qua header `X-User`.
- Mọi trạng thái (bài viết, mức nắm vững, chặng, bài đang chờ) nằm trong DB, nên tải lại trang vẫn tiếp tục đúng chỗ.
- Công tắc **Chi tiết kỹ thuật** ở góc trên hiện điểm thô, mastery dạng số, lý do planner chọn bài, công thức BKT và đồ thị 14 KC.
- Tài liệu API: `http://127.0.0.1:8000/api/docs`.
- Muốn thử mà không ghi vào DB thật, hãy chạy trên một bản sao:

```powershell
Copy-Item data/app.db data/tmp.db
python scripts/serve_web.py --db data/tmp.db
```

### Sửa lỗi bài viết

Khi nộp bài có máy phục vụ, trang kết quả tô lỗi ngay trên từng chữ của bài (màu theo 5 nhóm: chính tả và dấu câu, ngữ pháp, từ vựng, câu, liên kết). Bấm một lỗi để xem đề xuất, chấp nhận hoặc bỏ qua; "Áp dụng tất cả lỗi" chấp nhận mọi lỗi (không gồm gợi ý); bản đã sửa chép được hoặc tải về `.txt`. Kỹ năng có độ chính xác phát hiện dưới `diagnosis.min_precision` (K11, K12, chỉnh sửa không thuộc kỹ năng nào) hiện dạng gợi ý, gạch chân chấm. Quyết định lưu ở bảng `edit_decision` (cột `source`: từng lỗi hay hàng loạt). Không có máy phục vụ thì trang chỉ có điểm; bài đã chẩn đoán bằng phiên bản trước được dựng lại vị trí tô từ các câu Qwen đã lưu (không cần máy phục vụ).

Việc chạy một lần khi bật máy phục vụ (Colab/Kaggle):

```powershell
python scripts/check_error_highlights.py --serve   # 20 bài W&I dev: soát .local/error_highlight_check/index.html (không --serve: dùng chỉnh sửa vàng W&I)
python scripts/bench_correct.py                 # thời gian sửa bài 250 từ -> data/processed/correction_speed.json
Copy-Item data/app.db data/demo.db -Force; python scripts/seed_demo.py --db data/demo.db --stages 3 --serve   # hồ sơ mẫu có tô lỗi, chạy offline hôm demo
```

### Phân tích bài viết và luyện thêm

Trang kết quả mở đầu bằng ước lượng trình độ viết theo CEFR, luôn dạng khoảng (ví dụ "khoảng B1 (A2+ – B1+)": đoạn nấc ngắn nhất có tổng xác suất ≥ `analysis.cefr_interval_mass`), kèm tỉ lệ bài thử nghiệm có cấp thật nằm trong khoảng. Tiếp theo:
- câu mô tả mức của từng mặt (`config/analysis.yaml`), điểm mạnh và chỗ cần luyện;
- số liệu: số từ, số câu, từ mỗi câu, độ đa dạng từ vựng (MATTR, cửa sổ `analysis.mattr_window`);
- khi có chẩn đoán: số lỗi trên 100 từ và ba kỹ năng nhiều lỗi nhất.

Thẻ lỗi có nguyên nhân thường gặp của kỹ năng và nút **Giải thích**: câu mẫu (chỗ sửa, quy tắc, nguyên nhân) trước, lời Qwen sau có nhãn riêng; lời giải thích lưu lại nên bấm lần sau không gọi mô hình nữa.

Nút **Luyện thêm** (thẻ lỗi, tóm tắt lỗi, thẻ kỹ năng) mở một lượt `analysis.drill_length` bài của kỹ năng đó ở trang `/drill`. Lượt luyện thêm cập nhật mức nắm vững như bài trong chặng nhưng không thuộc chặng (bảng `drill`, `attempt.drill_id`), không có trợ lý hội thoại; sau khi nộp hiện đáp án và lời giải thích mẫu.

Đánh giá lời giải thích từng lỗi (cần máy phục vụ, chấm tay 40 mẫu):

```powershell
python scripts/eval_essay_explain.py --serve       # .local/essay_explain_eval/explain.csv: chấm cột correct = 1/0
python scripts/eval_essay_explain.py --summarize
```

### Ngữ pháp, từ vựng và tra cứu

Trang **Ngữ pháp** có thẻ cho từng kỹ năng: quy tắc, các ý chính, 3–4 cặp ví dụ sai/đúng, nguyên nhân người Việt hay sai, nút Luyện thêm, kỹ năng liên quan, nguồn. Trang **Từ vựng** liệt kê 2.809 từ NGSL theo tần suất, lọc theo cấp; mỗi từ có từ loại, cấp, định nghĩa tiếng Anh dễ và nghĩa tiếng Việt. Ô tìm kiếm trên cả hai trang tìm chung (BM25: gõ có dấu, không dấu, tiếng Anh hay dạng chia như *went* đều được). Thẻ lỗi trên bài viết có link tới thẻ ngữ pháp của kỹ năng; lỗi chọn từ có thêm link tới mục từ đúng.

**Kiểm tay thẻ ngữ pháp.** Thẻ chưa kiểm bị ẩn hoàn toàn (không hiện, không tìm thấy, không có link):

```powershell
python scripts/build_kb.py --preview   # .local/grammar_cards_preview.md: thẻ ghép đủ, đúng như sẽ hiện
# sửa data/curated/grammar_cards.yaml (hoặc config/kc.yaml), đặt reviewed: true cho thẻ đã kiểm
python scripts/build_kb.py
```

**Nghĩa tiếng Việt** do Qwen dịch (cần máy phục vụ), hiện kèm nhãn "do mô hình sinh, chưa kiểm" tới khi được kiểm:

```powershell
python scripts/translate_vocab.py --serve      # data/processed/kb/vocab_vi.csv (chạy lại thì dịch tiếp chỗ dở)
python scripts/build_kb.py
python scripts/review_vocab_sample.py          # 100 nghĩa ngẫu nhiên -> .local/vocab_review/vocab_vi_review.csv
# chấm cột correct (1/0), ghi nghĩa đúng vào fixed nếu sai, rồi:
python scripts/review_vocab_sample.py --summarize
Copy-Item .local/vocab_review/vocab_vi_review.csv data/processed/kb/; python scripts/build_kb.py
```

**Đánh giá tìm kiếm** trên 50 câu hỏi tiếng Việt soạn trước (`data/curated/kb_eval_questions.yaml`, không sửa sau khi đã đo), recall@3, không lọc:

```powershell
python scripts/eval_kb_search.py --confirmed --skip-group vocab_vi_en   # trước khi có nghĩa tiếng Việt: 40 câu
python scripts/eval_kb_search.py --confirmed                            # đủ 50 câu -> data/processed/kb/search_eval.json
```

### Trợ lý giải thích đa lượt

Khung trợ lý ở trang bài viết, trang luyện tập và trang **Trợ lý** (`/tutor`, nhiều cuộc trò chuyện; cuộc đang mở nằm trong địa chỉ trang) dùng chung một luồng trả lời (`src/chat/tutor.py`):

- **Tham chiếu bằng luật:** lỗi trên bài viết có số thứ tự hiện trên chỗ tô và trên thẻ lỗi; hỏi "lỗi thứ hai", "lỗi số 3", "lỗi cuối", "lỗi tiếp theo", "câu đó" được giải bằng code (có dấu hay không dấu đều được). Nút **Hỏi thêm trợ lý** trên thẻ lỗi đặt lỗi đó làm tiêu điểm. Số ngoài khoảng trả lời mẫu, không gọi mô hình.
- **Ý định:** luật từ khóa trong `config/chat_intents.yaml` trước (hỏi về lỗi, giải thích thêm, xin ví dụ, xin bài tương tự, hỏi kiến thức, muốn luyện trò chuyện, ngoài phạm vi), Qwen phân loại khi luật không khớp.
- **Có căn cứ:** câu hỏi kiến thức tra kho tri thức (thẻ ngữ pháp, từ vựng); nguồn hiện dưới câu trả lời. Thẻ chưa kiểm chỉ dùng phần trong `kc.yaml`, nghĩa tiếng Việt chưa kiểm không dùng. Không tìm thấy căn cứ thì ghi rõ câu trả lời do mô hình sinh.
- **Xin bài tương tự:** mở một lượt luyện thêm ngay trong khung chat (cùng lượt với trang `/drill`, có cập nhật mức nắm vững); bỏ bài trắc nghiệm có nhiều hơn hoặc không có phương án đúng.
- **Trí nhớ:** các lượt gần nhất (`chat.history_turns`), bản tóm tắt các lượt cũ do Qwen viết khi vượt `chat.summarize_after` lượt (bảng `chat_memory`), tiêu điểm do code giữ.
- Không có máy phục vụ: mọi câu hỏi vẫn có câu trả lời mẫu dựng từ dữ liệu.

Đánh giá trên 20 kịch bản soạn trước (`data/curated/tutor_eval_scenarios.yaml`: 10 hỏi lại về lỗi có tham chiếu, 10 hỏi kiến thức; không sửa sau khi đã đo):

```powershell
python scripts/eval_tutor.py --confirmed --db <bản sao đã build_kb>      # câu mẫu: kiểm tham chiếu, ý định, nguồn
python scripts/eval_tutor.py --confirmed --db <bản sao> --serve          # với Qwen; chấm cột correct trong .local/tutor_eval/tutor.csv
python scripts/eval_tutor.py --summarize
python scripts/count_ambiguous_mcq.py --db <bản sao>                     # số bài trắc nghiệm có != 1 phương án đúng
```

### Cá nhân hóa quá trình học

- **Bài kiểm tra đầu vào** (`/placement`): mời làm sau bài viết đầu, bỏ qua được (vẫn vào lại từ trang chủ). 16 câu từ kho, mỗi kỹ năng ít nhất một câu, độ khó theo một thang chung (đúng thì khó hơn, sai thì dễ hơn); mỗi câu cập nhật mức nắm vững bằng BKT. Kết quả: cấp ngữ pháp dạng khoảng trên cùng thang với cấp viết (bảng `learner_profile`; từ vựng và đọc hiểu để sau). Tham số ở khối `personal.placement`.
- **Sổ lỗi** (`/mistakes`): bảng `error_log` gộp lỗi trong bài viết (chỉnh sửa có kỹ năng) và bài làm sai; chỉnh sửa đã bấm "bỏ qua" bị ẩn. Lọc theo kỹ năng và nguồn, kèm số lỗi 7 ngày qua.
- **Bài từ lỗi của bạn**: sau khi chẩn đoán bài viết (cần máy phục vụ), mỗi chỉnh sửa thuộc kỹ năng có độ chính xác phát hiện ≥ `personal.own_errors.min_precision` thành một bài chọn câu đúng và một bài tự sửa, như kho ERRANT (câu chỉ khác hoa thường thì chỉ có bài tự sửa). Planner vẫn chọn kỹ năng; khi chọn bài trong chặng và luyện thêm, bài từ lỗi của chính người học được ưu tiên.
- **Ôn tập** (`/review`, thẻ "Ôn tập hôm nay" trên trang chủ): kỹ năng vào lịch khi một lượt làm bài đưa mức nắm vững qua θ = 0,75 (mức khởi tạo từ bài viết không tính); hộp Leitner 1, 3, 7, 14, 30 ngày, đúng hết thì lên hộp, sai thì về hộp đầu. Lượt ôn tách khỏi chặng.
- **Tiến bộ** (`/progress`): điểm 6 tiêu chí kèm dải sai số, lỗi trên 100 từ, mức nắm vững từng kỹ năng theo thời gian (bảng `mastery_history`), cấp CEFR qua các bài viết.

DB tạo trước được điền lịch sử mastery, sổ lỗi và lịch ôn từ dữ liệu cũ khi khởi động lần đầu. Kiểm tay bài sinh từ lỗi (50 bài từ 20 bài W&I dev, mục tiêu ≥ 90% hợp lệ; kết quả trong `.local/`):

```powershell
python scripts/check_own_exercises.py            # chỉnh sửa vàng W&I; --serve: chỉnh sửa của Qwen
# chấm cột valid (1/0) trong .local/own_exercise_check/sample.csv, rồi:
python scripts/check_own_exercises.py --summarize
```

### Học từ vựng

- **Nhóm từ** (`/words`): từ NGSL cấp A1–B2 chia theo cấp, trong mỗi cấp theo thứ hạng tần suất, mỗi nhóm 20 từ (nhóm cuối quá nhỏ gộp vào nhóm trước). Chủ đề chưa có, thêm sau khi có máy phục vụ. Cấp mặc định theo cấp viết, chưa có thì A2.
- **Thẻ ghi nhớ**: mặt sau có nghĩa tiếng Việt (nghĩa máy dịch chưa kiểm có nhãn), định nghĩa tiếng Anh, câu ví dụ. Mỗi từ một hộp Leitner (1, 3, 7, 14, 30 ngày, như ôn tập kỹ năng); "Nhớ" lên hộp, "Chưa nhớ" về hộp đầu. Tự đánh giá không tính vào mức nắm vững. Thẻ đến hạn ở `/words/review` và thẻ "Ôn từ hôm nay" trên trang chủ.
- **Làm bài** (10 câu mỗi lượt): chọn nghĩa (4 phương án) và điền từ vào câu ví dụ (gợi ý chữ cái đầu và nghĩa). Mỗi câu cập nhật mức nắm vững BKT của **nhóm** (bảng `vocab_mastery`, khởi tạo 0,1). Nhóm được tính là vững khi mức nắm vững ≥ θ **và** đã làm đúng ít nhất `vocab.mastered_min_words` = 15 từ khác nhau (nhóm ít từ hơn: đúng hết), vì BKT theo nhóm tăng rất nhanh sau vài câu đúng. Nghĩa tiếng Việt chỉ làm đáp án khi đã kiểm tay, còn lại dùng định nghĩa tiếng Anh NGSL. Làm sai một từ thì từ đó về hộp đầu, ôn vào ngày mai.
- Nhóm từ không nằm trong bảng `kc`, bài không nằm trong `exercise`: planner viết và mô phỏng không đổi. Tham số ở khối `vocab` của `config/settings.yaml`.

Câu ví dụ lấy từ bài đọc OneStopEnglish cùng cấp (8–25 từ, tối đa 3 câu mỗi từ; bảng `vocab_example`). `build_kb.py` tự dựng lại bước này; chạy riêng hoặc kiểm tay 50 câu điền từ (mục tiêu ≥ 90% hợp lệ):

```powershell
python scripts/build_vocab_examples.py [--db data/demo.db]
python scripts/check_vocab_examples.py           # -> .local/vocab_example_check/sample.csv, chấm cột valid (1/0)
python scripts/check_vocab_examples.py --summarize
```

### Luyện theo điểm ngữ pháp

- **Điểm ngữ pháp** (`/grammar`): 9 kỹ năng ngữ pháp (thì, hòa hợp chủ–vị, mạo từ, dạng từ, giới từ, trật tự từ, câu phức, số ít/số nhiều, cụm động từ) chia thành 30 điểm nhỏ (`data/curated/grammar_points.yaml`), ví dụ hiện tại hoàn thành, a/an hay the, giới từ sau tính từ. Quy tắc và ví dụ của điểm chỉ hiện khi đã kiểm tay (`reviewed: true`); tên điểm, kết quả và nút luyện luôn có.
- **Gán bài vào điểm** bằng luật trên phần câu bị sửa, mã ERRANT và nhãn spaCy (bảng `exercise_point`; `load_bank.py` tự gán lại khi nạp kho). Bài giáo trình gán theo tên mục. Độ phủ trên kho hiện tại: 97% bài của 9 kỹ năng có điểm cụ thể.
- **Luyện 5 câu theo điểm** (lượt luyện thêm chỉ chọn bài của điểm, không gồm bài cá nhân); mức nắm vững vẫn tính theo kỹ năng nên planner và mô phỏng không đổi. Mỗi điểm hiện tỉ lệ đúng 10 lần gần nhất.
- **Trang chủ**: khối "Hôm nay nên làm" (tối đa 4 việc: kiểm tra đầu vào, ôn kỹ năng, ôn từ, điểm ngữ pháp yếu nhất, nhóm từ đang học dở) và lưới các kỹ năng. Tham số ở khối `grammar_points` của `config/settings.yaml`.

```powershell
python scripts/classify_grammar_points.py [--db data/demo.db]   # gán lại điểm cho toàn kho, in độ phủ (~2 phút)
python scripts/classify_grammar_points.py --sample 100          # -> .local/grammar_point_check/sample.csv, chấm cột valid (1/0)
python scripts/classify_grammar_points.py --summarize           # mục tiêu ≥ 90% đúng điểm
```

### Đọc hiểu

- **Bài đọc** (`/reading`): 567 bài OneStopEnglish (A2/B1/B2), chọn cấp (mặc định theo cấp viết). Bài dài hơn 900 từ được cắt ở ranh giới đoạn. Từ khó (từ NGSL có cấp ≥ cấp bài) được tô màu, bấm xem nghĩa, link sang mục từ.
- **Câu hỏi** do Qwen sinh trên máy phục vụ (5 câu mỗi bài: ý chính, 2 chi tiết, nghĩa của từ, suy luận), chỉ giữ câu qua **kiểm tra tự trả lời**: một lượt gọi có bài đọc phải chọn đúng, một lượt không có bài đọc phải không chọn đúng; câu trích làm bằng chứng phải có trong bài. Trang luôn ghi rõ câu hỏi do mô hình sinh. Thứ tự phương án được trộn khi nạp.
- **Nộp bài**: mỗi câu cập nhật mức nắm vững BKT của 4 kỹ năng đọc (ý chính, chi tiết, từ trong ngữ cảnh, suy luận); kết quả kèm câu trích trong bài. Trang Tiến bộ có mục Đọc hiểu. Tham số ở khối `reading` của `config/settings.yaml`.

```powershell
python scripts/generate_reading_questions.py --serve      # chạy đến khi hết bài hoặc máy phục vụ ngừng; chạy lại thì tiếp tục
python scripts/load_reading_questions.py [--db data/demo.db]   # nạp câu đạt vào DB (build_kb.py cũng tự nạp)
python scripts/check_reading_questions.py                 # 50 câu -> .local/reading_check/sample.csv; --summarize (mục tiêu ≥ 90%)
```

### Hồ sơ mẫu cho demo

Hồ sơ mẫu chạy qua hệ thống thật: bài viết ELLIPSE thật, DeBERTa chấm thật, lộ trình và BKT thật; chỉ câu trả lời do người học giả lập (bộ mô phỏng ngày 9) đưa ra. Giao diện gắn nhãn "Hồ sơ mẫu — người học giả lập".

```powershell
Copy-Item data/app.db data/demo.db
python scripts/seed_demo.py --db data/demo.db --stages 3 --serve
```

`--serve` chấm và chẩn đoán qua máy phục vụ, nên bài viết mẫu có tô lỗi và lỗi theo kỹ năng (cần máy phục vụ đang chạy, xem mục dưới). Bỏ `--serve` thì chỉ chấm DeBERTa trên máy: vẫn có điểm, lộ trình và bài luyện, nhưng không có tô lỗi. Lần nào nạp lại kho bài vào `data/app.db` thì cũng tạo lại `data/demo.db` theo hai lệnh trên.

Hồ sơ mẫu học qua nhiều ngày (đồng hồ giả, `--days-per-stage`, mặc định 2): bài viết đầu và bài kiểm tra đầu vào, mỗi chặng một ngày, bài kiểm tra cuối chặng hôm sau, lượt ôn khi có kỹ năng đến hạn.

Script từ chối chạy vào `data/app.db`. Xóa một hồ sơ: `python scripts/purge_users.py --db <file> --users <tên>` (thêm `--yes` để xóa thật).

### Chế độ phát triển

Hai cửa sổ: API tự nạp lại khi sửa code Python, Vite tự nạp lại giao diện (mở `http://localhost:5173`, `/api` được chuyển sang cổng 8000):

```powershell
$env:TLCN_DB = "data/tmp.db"; uvicorn server.main:app --reload --port 8000
cd web; npm run dev
```

### Máy phục vụ mô hình (tùy chọn)

Không có máy phục vụ, ứng dụng vẫn chạy: DeBERTa chấm trên CPU và mastery chỉ suy ra từ điểm tiêu chí. Muốn chẩn đoán lỗi theo KC bằng Qwen:

1. Chạy `notebooks/model_serve.ipynb` trên máy có GPU (Kaggle, Colab hoặc máy riêng), trỏ `DEBERTA_DIR` và `QWEN_DIR` tới hai mô hình. Đặt `API_KEY` (trùng `TLCN_SERVE_KEY` ở bước 2). Bật `PUBLIC_TUNNEL` nếu muốn có URL công khai qua Cloudflare; khi đó `API_KEY` là bắt buộc, để rỗng thì notebook dừng ngay ở ô cấu hình.
2. Khai báo URL và khóa cho ứng dụng. Cách nhanh nhất là dùng file `.env` (không commit file này):

```powershell
Copy-Item .env.example .env      # lần đầu
```

```ini
TLCN_SERVE_URL=https://<địa-chỉ>.trycloudflare.com
TLCN_SERVE_KEY=<khóa>
```

   Ứng dụng đọc lại `.env` ở mỗi request. Khi URL tunnel đổi, sửa file rồi thao tác lại trên trang là được, không cần khởi động lại máy chủ.

   Có hai cách khác. Biến đặt trong shell được ưu tiên hơn `.env`:
   - đặt biến môi trường: `$env:TLCN_SERVE_URL = "..."`, `$env:TLCN_SERVE_KEY = "..."`;
   - sửa `serve.url` và `serve.api_key` trong `config/settings.yaml` (đừng commit khóa thật).

Nếu máy phục vụ lỗi, ứng dụng tự quay về chấm trên máy.

## Công cụ dòng lệnh

```powershell
python scripts/diagnose.py --user u1 --file bai_viet.txt     # chẩn đoán một bài viết (thêm --serve URL nếu có)
python scripts/try_bank.py K12                               # làm thử bài tập của một KC
python scripts/trace_path.py                                 # in vết lộ trình với người học giả lập
```

## Thí nghiệm

Mỗi lệnh chạy trọn một thí nghiệm, với seed cố định. Kết quả ghi vào `data/processed/<tên>/`, gồm các file csv và biểu đồ.

| Lệnh | Thí nghiệm |
|---|---|
| `python scripts/run_sim.py` | So 4 chính sách trên người học giả lập lấy từ ELLIPSE. |
| `python scripts/train_ppo.py` | Huấn luyện MaskablePPO cho P-Agent rồi đánh giá trên tập kiểm tra. |
| `python scripts/run_sim_budget.py` | So các chính sách với cùng ngân sách N bài. |
| `python scripts/run_improve.py --eval-only --no-ppo` | So KnowLP-G với ngẫu nhiên, thứ tự cố định và KnowLP. |

Thêm `--quick` để chạy thử bản nhỏ. Mọi tham số thí nghiệm nằm trong `config/settings.yaml`.
