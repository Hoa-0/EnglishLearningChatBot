# Nguồn dữ liệu và tài liệu

Mọi dữ liệu chỉ dùng phi thương mại cho học tập, lưu trên máy, không chia sẻ lại.

| Nguồn | Dùng vào | Giấy phép / điều kiện | Phiên bản | Ngày tải |
| --- | --- | --- | --- | --- |
| [W&I+LOCNESS (BEA-2019)](https://www.cl.cam.ac.uk/research/nl/bea2019st/) | Bài sửa lỗi K1–K8, K10–K11 | Phi thương mại | v2.1 | |
| [FCE (BEA-2019)](https://www.cl.cam.ac.uk/research/nl/bea2019st/) | Bài sửa lỗi cấp B2 | Phi thương mại | v2.1 | |
| [Write & Improve Corpus 2024](https://researchdatasets.cambridge.org/datasets/write-and-improve-corpus-2024) | Bài sửa lỗi, hiệu chỉnh mô phỏng | Nghiên cứu/giáo dục phi thương mại; chỉ LLM cục bộ hoặc API không lưu dữ liệu; không công bố dữ liệu dẫn xuất khi chưa được duyệt | | (form đã gửi: ) |
| [NUCLE](https://huggingface.co/datasets/nusnlp/NUCLE) | Dự phòng | NUS licence (nucle_license.pdf) | | (form đã gửi: ) |
| [ELLIPSE](https://zenodo.org/records/11217937) | Đề viết, phân bố điểm mô phỏng | CC BY 4.0 | | |
| [ESL Grammar The Way You Like It](https://human.libretexts.org/Bookshelves/Languages/English_as_a_Second_Language/ESL_Grammar_The_Way_You_Like_It_(Bissonnette)) | Bài ngữ pháp có đáp án (K2–K5, K8–K11), bài sắp xếp đoạn và 25 đoạn mẫu (K11–K12); `data/raw/textbooks/bissonnette/` (198 trang HTML, `scripts/fetch_bissonnette.py`), bài chọn tay trong `data/curated/` | CC BY-NC 4.0; ghi nguồn trên từng bài | Bản web LibreTexts (trang sửa đổi 9/2021) | 2026-12-03 |
| [College ESL Writers](https://oer.galileo.usg.edu/english-textbooks/14/) | **Chưa dùng trong kho**: bài đã chọn nằm ở `data/curated/_extension/`, xem README ở đó; `data/raw/textbooks/college_esl_writers.pdf` (tải thủ công bằng trình duyệt) | CC BY-NC-SA 4.0; ghi nguồn trên từng bài | PDF 299 trang, 2019 | 2026-12-03 |
| [British Council LearnEnglish – Writing](https://learnenglish.britishcouncil.org/free-resources/writing/b1) | 48 worksheet A2/B1/B2/C1 (12 mỗi cấp; không có A1): 497 bài (K8 130, K11 155, K7 92, K12 53, K10 31…), gồm bài chọn tay từ Task có đáp án và bài sinh từ 163 đoạn văn mẫu; `data/raw/textbooks/british_council/{a2,b1,b2,c1}/*.pdf` (tải thủ công bằng trình duyệt) | © British Council, dùng cá nhân; không công bố | Worksheet © 2019 | 2026-12-03 |
| [CEFR Companion Volume](https://rm.coe.int/16809ea0d4) | Mô tả KC | Council of Europe | 2020 | |
| [NGSL 1.2](https://www.newgeneralservicelist.com/new-general-service-list) | Từ vựng của kho tri thức: 2.800+ từ, định nghĩa tiếng Anh dễ, bảng lemma → dạng chia; `data/raw/kb/ngsl/` (`scripts/fetch_kb_sources.py`) | CC BY-SA 4.0 (Browne, Culligan, Phillips) | 1.2 | 2026-12-18 |
| [CEFR-J Vocabulary Profile + Octanove C1/C2](https://github.com/openlanguageprofiles/olp-en-cefrj) | Cấp CEFR theo từ loại cho từ NGSL (Octanove chỉ dùng khi CEFR-J không có từ); `data/raw/kb/cefrj/` | CEFR-J: miễn phí, ghi nguồn (Tono Lab, TUFS); Octanove: CC BY-SA 4.0 | CEFR-J 1.5, Octanove 1.0 | 2026-12-18 |
| [OneStopEnglish](https://github.com/nishkalavallabhi/OneStopEnglishCorpus) | Bài đọc của kho tri thức (189 bài × 3 mức), câu ví dụ cho bài điền từ vựng; câu hỏi đọc hiểu do Qwen sinh từ bài (`data/processed/reading/questions.jsonl`, dẫn xuất cùng giấy phép); mức → CEFR xấp xỉ: Elementary A2, Intermediate B1, Advanced B2 (nguồn không công bố cấp CEFR); `data/raw/kb/onestop/` | CC BY-SA 4.0 (Vajjala & Lučić 2018) | bản GitHub (master) | 2026-12-18 |
| [CEFR-J Grammar Profile](https://github.com/openlanguageprofiles/olp-en-cefrj) | Cấp CEFR của KC | Miễn phí, trích dẫn | 20180315 | |
| [English Grammar Profile](https://en.wikipedia.org/wiki/English_Profile) | Đối chiếu cấp CEFR | Miễn phí, phi thương mại | | |
| [Be Vietnam Pro](https://fonts.google.com/specimen/Be+Vietnam+Pro) | Phông chữ giao diện web, đóng gói cục bộ `web/src/theme/fonts/` (400–800, subset latin, latin-ext, vietnamese) | SIL Open Font License 1.1 | Google Fonts woff2 | 2026-12-17 |
