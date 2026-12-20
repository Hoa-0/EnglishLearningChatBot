"""Dịch nghĩa tiếng Việt cho từ NGSL bằng Qwen trên máy phục vụ (endpoint /chat, Qwen gốc).

    python scripts/translate_vocab.py --serve [--db bản_sao.db] [--limit 40]

Đọc từ trong bảng vocab (chạy build_kb.py trước), gửi theo lô (`kb.translate_batch`), ghi nối vào
data/processed/kb/vocab_vi.csv sau mỗi lô; chạy lại thì bỏ qua từ đã có (chạy tiếp được khi đứt). Dòng trả về sai
định dạng bị bỏ, lần chạy sau sẽ thử lại; nghĩa dài quá MAX_MEANING_CHARS thì giữ phần trước dấu chấm phẩy đầu
tiên (nếu phần đó vẫn dài quá thì bỏ dòng). Nghĩa là máy sinh: trang hiện nhãn "do mô hình sinh, chưa kiểm" cho tới
khi người dùng kiểm (review_vocab_sample.py). Chạy build_kb.py sau khi dịch để nạp nghĩa vào DB.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MAX_MEANING_CHARS = 60
SYSTEM = ("Bạn là từ điển Anh–Việt cho người học tiếng Anh. Với mỗi từ, trả lời đúng một dòng dạng `word: nghĩa`, "
          "nghĩa tiếng Việt ngắn gọn (tối đa 8 từ), nhiều nghĩa thì ngăn bằng dấu chấm phẩy, theo từ loại và định "
          "nghĩa tiếng Anh đã cho. Không giải thích thêm.")


def build_prompt(batch: list[dict]) -> list[dict]:
    lines = [f"{e['word']}{' (' + ', '.join(e['pos']) + ')' if e.get('pos') else ''}: {e['definition_en']}"
             for e in batch]
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": "Dịch nghĩa các từ sau:\n" + "\n".join(lines)}]


def parse_reply(reply: str, words: list[str]) -> dict[str, str]:
    wanted, out = set(words), {}
    for line in (reply or "").splitlines():
        m = re.match(r"^\s*(?:[-*•]\s*)?([A-Za-z][\w'’.-]*)\s*(?:\([^)]*\))?\s*:\s*(.*)$", line)
        if not m:
            continue
        w, meaning = m.group(1).lower(), m.group(2).strip().strip("`").strip()
        if len(meaning) > MAX_MEANING_CHARS:            # quá dài: giữ nghĩa đầu (trước dấu chấm phẩy) nếu đủ ngắn
            meaning = meaning.split(";", 1)[0].strip()
        if w in wanted and meaning and len(meaning) <= MAX_MEANING_CHARS:
            out[w] = meaning
    return out


def _done(out: Path) -> set[str]:
    if not out.exists():
        return set()
    with open(out, encoding="utf-8-sig", newline="") as f:
        return {r["word"] for r in csv.DictReader(f)}


def translate(entries: list[dict], out: Path, chat: Callable, batch: int, limit: int | None = None) -> int:
    done = _done(out)
    todo = [e for e in entries if e["word"] not in done][: limit if limit else None]
    out.parent.mkdir(parents=True, exist_ok=True)
    new = not out.exists()
    n = 0
    with open(out, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["word", "meaning_vi"])
        for i in range(0, len(todo), batch):
            chunk = todo[i:i + batch]
            try:
                got = parse_reply(chat(build_prompt(chunk), max_new_tokens=40 * len(chunk)),
                                  [e["word"] for e in chunk])
            except Exception as e:      # noqa: BLE001 — lỗi mạng/máy phục vụ: bỏ lô, lần sau thử lại
                print(f"  lô {i // batch + 1}: lỗi {e}", flush=True)
                continue
            for e in chunk:
                if e["word"] in got:
                    w.writerow([e["word"], got[e["word"]]])
                    n += 1
            f.flush()
            print(f"  {min(i + batch, len(todo))}/{len(todo)}  (+{len(got)})", flush=True)
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--serve", action="store_true", help="dùng Qwen trên máy phục vụ (bắt buộc)")
    ap.add_argument("--db", help="DB đã chạy build_kb.py (mặc định DB của ứng dụng)")
    ap.add_argument("--limit", type=int, help="chỉ dịch N từ (thử)")
    args = ap.parse_args(argv)
    if not args.serve:
        print("Cần --serve: dịch chạy bằng Qwen trên máy phục vụ (notebooks/model_serve.ipynb, TLCN_SERVE_URL).")
        return 2
    from src import config
    from src.db import connect
    from src.diagnosis.service import serve_from_config
    config.load_env()
    settings = config.load_settings()
    serve = serve_from_config(settings)
    if serve is None:
        print("Chưa đặt TLCN_SERVE_URL: bật notebooks/model_serve.ipynb và đặt URL máy phục vụ.")
        return 1
    db = Path(args.db) if args.db else config.db_path()
    con = connect(db)
    entries = [{"word": r["word"], "pos": json.loads(r["pos"]), "definition_en": r["definition_en"] or ""}
               for r in con.execute("SELECT word, pos, definition_en FROM vocab ORDER BY rank IS NULL, rank")]
    if not entries:
        print("Bảng vocab rỗng: chạy python scripts/build_kb.py trước.")
        return 1
    out = ROOT / settings["kb"]["processed_dir"] / "vocab_vi.csv"
    n = translate(entries, out, serve.chat, settings["kb"]["translate_batch"], args.limit)
    left = len(entries) - len(_done(out))
    print(f"Dịch thêm {n} từ → {out.relative_to(ROOT)}; còn {left} từ chưa có nghĩa"
          + (" (chạy lại để thử tiếp)." if left else ". Chạy python scripts/build_kb.py để nạp."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
