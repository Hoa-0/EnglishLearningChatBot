"""Tải các trang của giáo trình Bissonnette (LibreTexts) về data/raw/textbooks/bissonnette/.

Chạy từ thư mục project:  python scripts/fetch_bissonnette.py
Lưu nguyên HTML từng trang (đây là dữ liệu gốc, các bước sau chỉ đọc) và index.json gồm url, đường dẫn, ngày tải.
Bỏ qua trang đã có; cách nhau DELAY_S giây giữa hai lần tải để không làm phiền máy chủ.
Giấy phép: CC BY-NC 4.0, ghi nguồn trên từng bài tập.
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "textbooks" / "bissonnette"
BASE = ("https://human.libretexts.org/Bookshelves/Languages/English_as_a_Second_Language/"
        "ESL_Grammar_The_Way_You_Like_It_(Bissonnette)")
BOOKS = ["01%3A_Book_1", "02%3A_Book_2", "03%3A_Book_3", "04%3A_Book_4", "05%3A_Book_5"]
DELAY_S = 1.0
UA = "Mozilla/5.0 (personal study project; polite crawler)"


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", errors="replace")


def child_links(html: str, parent_path: str) -> list[str]:
    """Đường dẫn con trực tiếp hoặc gián tiếp của parent_path (đã mã hóa URL)."""
    prefix = BASE + "/" + parent_path + "/"
    found = set()
    for href in re.findall(r'href="([^"#?]+)"', html):
        href = href.replace("&amp;", "&")
        if href.startswith(prefix):
            found.add(href[len(BASE) + 1:].rstrip("/"))
    return sorted(found)


def local_name(path: str, out: Path = OUT) -> Path:
    """Tên file cho một trang. Nối ".html" chứ không dùng with_suffix: tên như "2.1.01__Lesson_1"
    có dấu chấm, with_suffix sẽ cắt thành "2.1.html" và các trang đè lên nhau."""
    parts = [re.sub(r"[^A-Za-z0-9._-]+", "_", urllib.parse.unquote(p))[:80] for p in path.split("/")]
    *dirs, name = parts
    return out.joinpath(*dirs, name + ".html")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    index_path = OUT / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
    queue, seen = list(BOOKS), set()
    while queue:
        path = queue.pop(0)
        if path in seen:
            continue
        seen.add(path)
        dest = local_name(path)
        if dest.exists():
            html = dest.read_text(encoding="utf-8")
        else:
            url = BASE + "/" + path
            try:
                html = fetch(url)
            except Exception as e:                       # noqa: BLE001 — ghi lại rồi đi tiếp
                print(f"  LỖI {urllib.parse.unquote(path)}: {e}")
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(html, encoding="utf-8")
            index[path] = {"url": url, "file": str(dest.relative_to(OUT)).replace("\\", "/"),
                           "fetched": date.today().isoformat()}
            index_path.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"  {len(index):4} {urllib.parse.unquote(path)}")
            time.sleep(DELAY_S)
        queue.extend(p for p in child_links(html, path) if p not in seen)
    print(f"Xong: {len(index)} trang trong {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
