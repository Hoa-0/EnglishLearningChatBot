"""Nạp kho tri thức vào DB: thẻ ngữ pháp, từ vựng NGSL (cấp + nghĩa tiếng Việt nếu đã dịch), bài đọc OneStopEnglish.

    python scripts/build_kb.py                  # nạp vào DB của ứng dụng (config.db_path(), TLCN_DB thay thế)
    python scripts/build_kb.py --db bản_sao.db  # nạp vào DB khác
    python scripts/build_kb.py --preview        # chỉ ghi .local/grammar_cards_preview.md để kiểm tay thẻ

Ghi đè toàn bộ bảng kb_item và vocab, không đụng bảng khác. Nguồn: data/raw/kb/ (scripts/fetch_kb_sources.py),
data/curated/grammar_cards.yaml, data/processed/kb/vocab_vi.csv (+ vocab_vi_review.csv) nếu có.
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import config  # noqa: E402
from src.db import connect, create_schema  # noqa: E402
from src.kb.grammar import load_cards_from_config, render_preview  # noqa: E402
from src.kb.sources import attach_levels, load_cefr_levels, load_ngsl, load_onestop  # noqa: E402
from src.kb.store import read_vi_csv, write_kb  # noqa: E402
from src.vocab.examples import build_examples  # noqa: E402
from src.reading.store import load_questions  # noqa: E402

PREVIEW = ROOT / ".local" / "grammar_cards_preview.md"
MIN_READINGS = 100


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", help="đường dẫn DB (mặc định DB của ứng dụng)")
    ap.add_argument("--preview", action="store_true", help="chỉ ghi bản xem trước thẻ ngữ pháp")
    args = ap.parse_args(argv)

    cards = load_cards_from_config()
    if args.preview:
        PREVIEW.parent.mkdir(parents=True, exist_ok=True)
        PREVIEW.write_text(render_preview(cards), encoding="utf-8")
        print(f"Ghi {PREVIEW.relative_to(ROOT)} ({len(cards)} thẻ, {sum(c['reviewed'] for c in cards)} đã kiểm).")
        return 0

    kb = config.load_settings()["kb"]
    raw, processed = ROOT / kb["raw_dir"], ROOT / kb["processed_dir"]
    try:
        vocab = load_ngsl(raw / "ngsl/NGSL_12_with_English_definitions.xlsx",
                          raw / "ngsl/NGSL_12_lemmatized_for_teaching.csv", raw / "ngsl/NGSL_12_stats.csv")
        attach_levels(vocab, load_cefr_levels([raw / "cefrj/cefrj-vocabulary-profile-1.5.csv",
                                               raw / "cefrj/octanove-vocabulary-profile-c1c2-1.0.csv"]))
    except FileNotFoundError as e:
        print(f"Thiếu file nguồn {e}. Chạy trước: python scripts/fetch_kb_sources.py")
        return 1
    readings = load_onestop(raw / "onestop")
    vi = read_vi_csv(processed / "vocab_vi.csv")

    db = Path(args.db) if args.db else config.db_path()
    if not db.exists():
        print(f"Không thấy DB {db}. Chạy python scripts/init_db.py trước (hoặc chép data/app.db sang bản sao).")
        return 1
    con = connect(db)
    create_schema(con)
    counts = write_kb(con, cards, vocab, readings, vi)
    coverage = build_examples(con, config.load_settings())   # câu ví dụ trỏ vào bài đọc: dựng lại cùng kho
    rq = load_questions(con, config.load_settings()["reading"]["questions_file"])   # câu hỏi đọc hiểu đã sinh
    con.close()
    levels = Counter(r["cefr"] for r in readings)
    print(f"DB {db}: thẻ ngữ pháp {counts['grammar']} ({sum(c['reviewed'] for c in cards)} đã kiểm, phần còn lại "
          f"đang ẩn), từ vựng {counts['vocab']} ({sum(1 for v in vocab if v['cefr'])} có cấp, "
          f"{sum(1 for w in vocab if w['word'] in vi)} có nghĩa tiếng Việt), bài đọc {counts['reading']} "
          f"({dict(sorted(levels.items()))}).")
    print(f"Câu hỏi đọc hiểu: {rq['passages']} bài, {rq['questions']} câu.")
    print("Câu ví dụ từ vựng (từ có câu / tổng): " + ", ".join(f"{lv} {a}/{b}" for lv, (a, b) in coverage.items()))
    if counts["reading"] < MIN_READINGS or not {"A2", "B1", "B2"} <= set(levels):
        print(f"CẢNH BÁO: bài đọc dưới {MIN_READINGS} hoặc thiếu cấp A2/B1/B2.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
