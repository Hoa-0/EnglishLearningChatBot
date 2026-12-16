"""Sinh câu hỏi đọc hiểu cho bài OneStopEnglish bằng Qwen trên máy phục vụ, lọc bằng kiểm tra tự trả lời.

    python scripts/generate_reading_questions.py --serve [--max-passages N] [--retry-failed] [--workers N] [--db data/app.db]

Chạy lần lượt (xen kẽ A2/B1/B2) cho đến khi hết bài hoặc máy phục vụ ngừng trả lời; mỗi bài ghi ngay một dòng vào
reading.questions_file nên chạy lại thì tiếp từ chỗ dừng. --retry-failed: làm lại bài invalid/error.
--workers: số bài chạy song song; mặc định bằng số bản Qwen máy phục vụ báo (notebook QWEN_REPLICAS).
Sau đó nạp vào DB: python scripts/load_reading_questions.py [--db ...] (build_kb.py cũng tự nạp).
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import config  # noqa: E402
from src.db import connect  # noqa: E402
from src.reading.generate import pick_workers, read_rows, recheck_row, run  # noqa: E402
from src.reading.text import trim_passage  # noqa: E402


def readings(db: Path) -> list[dict]:
    con = connect(db)
    out = [{"id": r[0], "title": r[1], "cefr": r[2], "text": json.loads(r[3]).get("text", "")}
           for r in con.execute("SELECT id, title, cefr, body FROM kb_item WHERE kind = 'reading' ORDER BY id")]
    con.close()
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--serve", action="store_true", help="dùng máy phục vụ (TLCN_SERVE_URL) — bắt buộc")
    ap.add_argument("--db", help="DB có kho bài đọc (mặc định DB của ứng dụng)")
    ap.add_argument("--max-passages", type=int)
    ap.add_argument("--retry-failed", action="store_true")
    ap.add_argument("--workers", type=int, help="số bài chạy song song (mặc định: số bản Qwen của máy phục vụ)")
    ap.add_argument("--recheck", action="store_true",
                    help="chạy kiểm 'chỉ một phương án đúng' + từ vựng có trong bài cho các bài đã sinh trước đó")
    a = ap.parse_args(argv)
    if not a.serve:
        print("Cần --serve: câu hỏi do Qwen trên máy phục vụ sinh.")
        return 1
    for k, v in config.load_env().items():
        os.environ.setdefault(k, v)
    from src.diagnosis.service import serve_from_config
    serve = serve_from_config()
    if serve is None:
        print("Chưa cấu hình máy phục vụ (TLCN_SERVE_URL).")
        return 1
    try:
        h = serve.chat.health()
    except RuntimeError as e:
        print("Máy phục vụ không trả lời: " + str(e).split(" tại ")[0])
        return 1
    if not h.get("chat"):
        print("Máy phục vụ chưa nạp Qwen (chat).")
        return 1
    cfg = config.load_settings()["reading"]
    db = Path(a.db) if a.db else config.db_path()
    rs = readings(db)
    out = ROOT / cfg["questions_file"]
    if a.recheck:
        return recheck(serve.chat, rs, out, cfg)
    workers = pick_workers(a.workers, h)
    print(f"{len(rs)} bài đọc; ghi vào {out.relative_to(ROOT)}; {workers} bài song song")
    res = run(serve.chat, rs, out, cfg, max_passages=a.max_passages, retry_failed=a.retry_failed,
              health=lambda: bool(serve.chat.health().get("chat")), workers=workers)
    print(f"Xong lượt này: {res['done']} bài, {res['passed']} câu đạt; dừng vì: {res['stopped'] or 'hết bài'}.")
    return 0


def recheck(chat, rs: list[dict], out: Path, cfg: dict) -> int:
    texts = {r["id"]: trim_passage(r["text"], int(cfg["max_words"])) for r in rs}
    rows = read_rows(out)
    before = sum(1 for r in rows.values() for q in r.get("questions") or [] if q.get("passed"))
    for i, (rid, row) in enumerate(rows.items(), 1):
        if rid in texts:
            rows[rid] = recheck_row(chat, row, texts[rid], cfg)
            print(f"  [{i}/{len(rows)}] {rid}", flush=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows.values()), encoding="utf-8")
    tmp.replace(out)
    after = sum(1 for r in rows.values() for q in r.get("questions") or [] if q.get("passed"))
    print(f"Kiểm lại xong: {before} → {after} câu đạt.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
