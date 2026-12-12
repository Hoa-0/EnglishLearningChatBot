"""Tải nguồn của kho tri thức về data/raw/kb/ (dữ liệu gốc, các bước sau chỉ đọc).

    python scripts/fetch_kb_sources.py            # bỏ qua file đã có
    python scripts/fetch_kb_sources.py --force    # tải lại tất cả

Nguồn (giấy phép ghi trong SOURCES.md):
- NGSL 1.2 (CC BY-SA 4.0): danh sách từ kèm định nghĩa tiếng Anh dễ, bảng lemma → các dạng chia, thứ hạng tần suất.
- CEFR-J Vocabulary Profile 1.5 + Octanove C1/C2 1.0 (Open Language Profiles): cấp CEFR theo từ loại.
- OneStopEnglish (CC BY-SA 4.0): 189 bài × 3 mức (Elementary, Intermediate, Advanced).
Lỗi tải một file thì in URL để tải tay rồi thử tiếp; cuối cùng thoát mã 1 nếu có file lỗi.
"""
import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "data" / "raw" / "kb"
UA = "Mozilla/5.0 (personal study project)"
NGSL = "https://www.newgeneralservicelist.com/s/"
CEFRJ = "https://raw.githubusercontent.com/openlanguageprofiles/olp-en-cefrj/master/"
OSE_API = "https://api.github.com/repos/nishkalavallabhi/OneStopEnglishCorpus/contents/"
OSE_RAW = "https://raw.githubusercontent.com/nishkalavallabhi/OneStopEnglishCorpus/master/"
OSE_DIR = "Texts-SeparatedByReadingLevel"
DELAY_S = 0.2


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def plan() -> list[tuple[str, Path]]:
    """Danh sách (URL, đường dẫn đích). OneStopEnglish cần liệt kê thư mục qua GitHub API."""
    items = [(NGSL + f, OUT / "ngsl" / f) for f in
             ("NGSL_12_with_English_definitions.xlsx", "NGSL_12_lemmatized_for_teaching.csv",
              "NGSL_12_stats.csv")]
    items += [(CEFRJ + f, OUT / "cefrj" / f) for f in
              ("cefrj-vocabulary-profile-1.5.csv", "octanove-vocabulary-profile-c1c2-1.0.csv", "README.md")]
    items.append((OSE_RAW + "LICENSE.markdown", OUT / "onestop" / "LICENSE.markdown"))
    for sub in json.loads(get(OSE_API + OSE_DIR)):
        if sub["type"] != "dir":
            continue
        for f in json.loads(get(OSE_API + sub["path"])):
            if f["type"] == "file" and f["name"].lower().endswith(".txt"):
                items.append((f["download_url"], OUT / "onestop" / sub["name"] / f["name"]))
    return items


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--force", action="store_true", help="tải lại cả file đã có")
    args = ap.parse_args(argv)
    try:
        items = plan()
    except OSError as e:
        print(f"Không liệt kê được thư mục OneStopEnglish trên GitHub ({e}). Tải tay thư mục {OSE_DIR} "
              f"của repo nishkalavallabhi/OneStopEnglishCorpus vào {OUT / 'onestop'}.")
        return 1
    failed, done = [], 0
    for url, dest in items:
        if dest.exists() and not args.force:
            continue
        try:
            data = get(url)
        except OSError as e:
            failed.append((url, dest, e))
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        done += 1
        time.sleep(DELAY_S)
    for name in ("ngsl", "cefrj", "onestop"):
        n = sum(1 for p in (OUT / name).rglob("*") if p.is_file()) if (OUT / name).exists() else 0
        print(f"{name}: {n} file")
    print(f"Tải mới {done} file.")
    for url, dest, e in failed:
        print(f"LỖI {e}: {url}\n  → tải tay file này vào {dest.parent}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
