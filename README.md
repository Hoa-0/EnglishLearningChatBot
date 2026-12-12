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
| Giao diện | Streamlit: Viết → Chẩn đoán → Lộ trình → Viết lại, trang Gia sư AI đa lượt và Nguồn. |

## Cấu trúc thư mục

```
app/app.py                 giao diện Streamlit
config/
  settings.yaml            mọi tham số: θ, τ, BKT, planner, mô phỏng, RL, chẩn đoán, máy phục vụ
  kc.yaml                  14 KC (mã, tên, tiêu chí, cấp CEFR, nhãn ERRANT)
  edges.yaml               cạnh tiên quyết và cặp tương đồng
src/
  config.py, db.py         đọc cấu hình; lược đồ SQLite
  kc/graph.py              SkillGraph: đồ thị tiên quyết + tương đồng
  scoring/                 DeBERTa score(text); điểm tiêu chí -> mastery
  bank/                    đọc M2, sinh bài ERRANT và bài giáo trình, chấm đáp án
  bkt/                     cập nhật BKT, lưu kết quả làm bài
  planner/                 chọn mục tiêu, P/S/D-Agent, KnowLP-G, phiên học, chỉ số E_p
  diagnosis/               gán lỗi theo KC bằng ERRANT, đánh giá GEC, client gọi máy phục vụ
  chat/                    lưu hội thoại, dựng ngữ cảnh cá nhân hóa, gọi Qwen và kiểm tra lộ đáp án
  sim/                     người học giả lập và bộ chạy mô phỏng
  rl/                      môi trường Gymnasium cho PPO
scripts/                   các bước xử lý dữ liệu, chạy thí nghiệm, công cụ dòng lệnh
notebooks/
  model_deberta_final.ipynb   huấn luyện DeBERTa (Colab)
  qwen-gec-lora.ipynb         huấn luyện Qwen sửa câu bằng LoRA (Kaggle/Colab, 1–2 GPU)
  model_serve.ipynb           API FastAPI phục vụ DeBERTa, Qwen sửa câu và chatbot (/score, /correct, /chat)
tests/                     pytest
data/
  raw/                     dữ liệu gốc: W&I+LOCNESS, FCE, ELLIPSE, giáo trình (HTML, PDF)
  curated/                 bài chọn tay từ giáo trình (YAML)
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
python scripts/load_bank.py    # nạp kho bài tập vào bảng exercise
pytest
```

Sau đó chạy ứng dụng như mục dưới.

## Dựng lại dữ liệu và mô hình từ đầu

Chỉ cần khi muốn sinh lại kho bài hoặc huấn luyện lại mô hình. Chạy mọi lệnh từ thư mục project.

> `data/curated/` đã được soát và sửa tay, kể cả nhãn KC. Đừng chạy lại `extract_model_paragraphs.py`: script này ghi đè `data/curated/model_paragraphs.yaml`. `fetch_bissonnette.py` thì bỏ qua các trang đã có, nên không cần chạy lại.

**1. Dữ liệu gốc** đã có trong `data/raw/`. W&I 2024 và NUCLE không nằm trong repo; pipeline không dùng hai bộ này. Kiểm tra:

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
python scripts/extract_model_paragraphs.py   # đoạn văn mẫu -> data/curated/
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

## Chạy ứng dụng

```powershell
streamlit run app/app.py
```

- Người dùng được xác định bằng tham số URL `?user=...`, ví dụ `http://localhost:8501/?user=u1`.
- Mọi trạng thái nằm trong `data/app.db`, nên tải lại trang vẫn tiếp tục đúng chỗ.
- Muốn thử mà không ghi vào DB thật, hãy chạy trên một bản sao:

```powershell
Copy-Item data/app.db data/tmp.db
$env:TLCN_DB = "data/tmp.db"
streamlit run app/app.py
```


## Gia sư AI đa lượt

Ứng dụng có trang **5. Gia sư AI** với bốn chế độ: hỏi đáp tự do, gợi ý bài tập không tiết lộ đáp án, giải thích lỗi sai gần nhất và gợi ý nội dung nên ôn. Hội thoại được lưu theo người học trong hai bảng SQLite `chat_session` và `chat_message`; ngữ cảnh lấy từ bài viết gần nhất, chẩn đoán ERRANT/KC, mastery và bài đang làm.

Để bật phản hồi Qwen:

1. Mở `notebooks/model_serve.ipynb`, cấu hình `QWEN_DIR` như hướng dẫn hiện có và chạy notebook. Endpoint mới là `POST /chat`.
2. Nếu bật `PUBLIC_TUNNEL`, đặt `API_KEY` khác rỗng trong notebook và chỉ chia sẻ khóa với người dùng ứng dụng. Không commit khóa thật.
3. Trên máy chạy Streamlit, đặt `TLCN_SERVE_URL` và `TLCN_SERVE_KEY` (nếu có API_KEY) theo phần hướng dẫn máy phục vụ bên dưới.
4. Chạy lại ứng dụng. Endpoint hội thoại dùng **Qwen3 base với LoRA sửa lỗi được tắt**, không dùng adapter GEC để sinh lời giải thích. Khi máy Qwen chưa khả dụng, giao diện ghi rõ và dùng phản hồi dự phòng theo dữ liệu hệ thống.

Chế độ gợi ý không đưa đáp án bài tập đang chờ vào ngữ cảnh gửi cho mô hình. Phản hồi được kiểm tra với đáp án lưu trong DB; nếu phát hiện trùng đáp án, hệ thống thay bằng gợi ý dự phòng.


### Máy phục vụ mô hình (tùy chọn)

Không có máy phục vụ, ứng dụng vẫn chạy: DeBERTa chấm trên CPU và mastery chỉ suy ra từ điểm tiêu chí. Muốn chẩn đoán lỗi theo KC bằng Qwen:

1. Chạy `notebooks/model_serve.ipynb` trên máy có GPU (Kaggle, Colab hoặc máy riêng), trỏ `DEBERTA_DIR` và `QWEN_DIR` tới hai mô hình. Đặt `API_KEY` thành một giá trị bí mật khác rỗng. Bật `PUBLIC_TUNNEL` nếu muốn có URL công khai qua Cloudflare.
2. Khai báo URL và khóa cho ứng dụng theo một trong hai cách:
   - sửa `serve.url` và `serve.api_key` trong `config/settings.yaml` (đừng commit khóa thật);
   - hoặc đặt biến môi trường (cách này an toàn hơn):

```powershell
$env:TLCN_SERVE_URL = "https://<địa-chỉ>.trycloudflare.com"
$env:TLCN_SERVE_KEY = "<khóa>"
streamlit run app/app.py
```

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
