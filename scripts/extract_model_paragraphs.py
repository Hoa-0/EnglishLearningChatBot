"""Trích đoạn văn mẫu từ các trang Bissonnette đã tải -> data/curated/model_paragraphs.yaml (ngày 4).

Chạy từ thư mục project:  python scripts/extract_model_paragraphs.py
Đoạn văn = một khối văn bản >= MIN_SENTENCES câu, có tiêu đề ngắn ngay phía trên. File sinh ra dùng để
sinh bài K12 (sắp xếp câu) và K11 (che từ nối); đọc lại và sửa tay nếu cần trước khi nạp kho.
"""
import html
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.bank.textbook import split_sentences  # noqa: E402

RAW = ROOT / "data" / "raw" / "textbooks" / "bissonnette"
OUT = ROOT / "data" / "curated" / "model_paragraphs.yaml"
MIN_SENTENCES = 4

# (đường dẫn trang trong index.json, số quyển, tên mục)
PAGES = [
    ("01%3A_Book_1/1.12%3A_Writing_Passages", 1, "1.12 Writing Passages"),
    ("02%3A_Book_2/2.06%3A_Comparative_and_Superlative/2.6.04%3A_Paragraphs_for_Writing", 2,
     "2.6.4 Paragraphs for Writing"),
    ("02%3A_Book_2/2.07%3A_Model_Paragraphs", 2, "2.7 Model Paragraphs"),
    ("05%3A_Book_5/5.09%3A_Academic_Writing_Overview/5.9.01%3A_Choosing_a_Place_to_Go_on_a_Vacation", 5,
     "5.9.1 Sample Paragraphs"),
]
# Đoạn có lỗi trong chính sách, không dùng làm văn mẫu
SKIP = {
    ("1.12 Writing Passages", "School Days"),            # câu đầu cụt: "were different from."; dùng bản 2.6.4
    ("5.9.1 Sample Paragraphs", "Three Places I Have Visited"),   # "i HAVE BEEN BACK TO Paris"
    ("5.9.1 Sample Paragraphs", "More about Topic Sentences and Controlling Ideas"),  # câu cuối dẫn vào ví dụ ("...:")
}


def page_lines(raw_html: str) -> list[str]:
    m = re.search(r'<section class="mt-content-container">(.*?)</section>', raw_html, re.S)
    body = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", m.group(1) if m else "", flags=re.S)
    body = re.sub(r"<(br|/p|/li|/h\d|/div)[^>]*>", "\n", body)
    text = html.unescape(re.sub(r"<[^>]+>", "", body))
    return [" ".join(line.split()) for line in text.splitlines() if line.strip()]


def is_title(line: str) -> bool:
    return len(line) <= 80 and not line.endswith((".", "?", ":")) and len(split_sentences(line)) == 1


def main() -> int:
    index = json.loads((RAW / "index.json").read_text(encoding="utf-8"))
    out, seen = [], set()
    for path, volume, section in PAGES:
        entry = index[path]
        lines = page_lines((RAW / entry["file"]).read_text(encoding="utf-8"))
        for prev, line in zip(lines, lines[1:]):
            if not is_title(prev) or len(split_sentences(line)) < MIN_SENTENCES or line.startswith("This page"):
                continue
            title = prev.strip()
            key = split_sentences(line)[1]           # câu thứ 2: trùng giữa các trang dù câu đầu khác chút
            if (section, title) in SKIP or key in seen:
                continue
            seen.add(key)
            out.append({"id": f"biss{volume}-{len(out) + 1:02d}", "title": title, "text": line,
                        "source": {"book": "bissonnette", "volume": volume, "section": section,
                                   "url": entry["url"], "title": title}})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(yaml.safe_dump(out, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")
    for p in out:
        print(f"  {p['id']:9} {len(split_sentences(p['text'])):3} câu  {p['source']['section']:28} {p['title']}")
    print(f"Đã ghi {len(out)} đoạn vào {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
