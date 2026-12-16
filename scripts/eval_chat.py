"""MR6 · Đánh giá trợ lý giải thích lỗi: 40 lời giải thích (chấm tay) và 20 gợi ý (kiểm tra lộ đáp án).

Chạy từ thư mục project (chỉ ĐỌC DB, không ghi attempt hay chat):
    python scripts/eval_chat.py                       # sinh mẫu -> data/processed/chat_eval/
    python scripts/eval_chat.py --serve <URL>         # dùng Qwen trên máy phục vụ (mặc định: .env / settings)
    python scripts/eval_chat.py --template            # chỉ dùng câu mẫu, kể cả khi có máy phục vụ
    python scripts/eval_chat.py --summarize           # sau khi chấm tay explain.csv: tính tỉ lệ đúng, khớp KC

Lời giải thích: bài chọn ngẫu nhiên (seed cố định, rải đều theo KC), người học trả lời SAI (src.bank.answers).
Chấm tay trong explain.csv: cột `correct_ok` (giải thích đúng?) và `kc_ok` (khớp KC của bài?) ghi y hoặc n.
Gợi ý: kiểm tra tự động bằng cùng hàm `leaks` của ứng dụng (đáp án xuất hiện trong gợi ý) và ghi hint.csv để
soát tay thêm cột `leak_manual` (y nếu gợi ý vẫn để lộ đáp án theo cách khác, ví dụ nói gần như nguyên văn).
"""
import argparse
import csv
import json
import os
import random
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.bank.answers import wrong_answer  # noqa: E402
from src.bkt.store import load_exercise  # noqa: E402
from src.chat.bot import LLM_LABEL, ChatBot, leaks  # noqa: E402
from src.chat.context import exercise_context, format_answer, format_key  # noqa: E402
from src.config import db_path, load_env, load_kcs, load_settings  # noqa: E402
from src.diagnosis.service import serve_from_config  # noqa: E402

OUT = ROOT / "data" / "processed" / "chat_eval"


def sample_ids(con: sqlite3.Connection, n: int, rng: random.Random) -> list[int]:
    """n bài rải đều theo KC (vòng lần lượt qua các KC), mỗi KC lấy ngẫu nhiên, không trùng."""
    by_kc = defaultdict(list)
    for eid, kc in con.execute("SELECT id, kc FROM exercise ORDER BY id"):
        by_kc[kc].append(eid)
    for ids in by_kc.values():
        rng.shuffle(ids)
    order = [k["code"] for k in load_kcs() if by_kc.get(k["code"])]
    out, i = [], 0
    while len(out) < n and any(by_kc[k] for k in order):
        k = order[i % len(order)]
        if by_kc[k]:
            out.append(by_kc[k].pop())
        i += 1
    return out


def generate(a) -> int:
    load_env()
    if a.serve:
        os.environ["TLCN_SERVE_URL"] = a.serve
    cfg = load_settings()
    serve = None if a.template else serve_from_config(cfg)
    bot = ChatBot(serve.chat if serve else None, cfg)
    con = sqlite3.connect(f"file:{db_path()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    OUT.mkdir(parents=True, exist_ok=True)
    mode = "llm" if serve else "template"
    print(f"Chế độ: {mode}" + (f" ({serve.url})" if serve else ""))

    rows = []
    for i, eid in enumerate(sample_ids(con, a.n_explain, random.Random(f"{a.seed}:explain")), 1):
        ex = load_exercise(con, eid)
        ans = wrong_answer(ex)
        text, src = bot.explain(exercise_context(ex, answer=ans, correct=False))
        text = text.split(LLM_LABEL, 1)[-1].strip()      # chấm riêng lời Qwen, bỏ phần câu mẫu đứng trước
        rows.append({"n": i, "exercise_id": eid, "kc": ex["kc"], "type": ex["type"], "prompt": ex["prompt"],
                     "answer": format_answer(ex, ans), "key": format_key(ex), "explanation": text, "source": src,
                     "error": bot.last_error or "", "correct_ok": "", "kc_ok": ""})
        print(f"  giải thích {i}/{a.n_explain} {ex['kc']} {ex['type']} [{src}]")
    _write(OUT / "explain.csv", rows)

    hints, n_leak = [], 0
    for i, eid in enumerate(sample_ids(con, a.n_hint, random.Random(f"{a.seed}:hint")), 1):
        ex = load_exercise(con, eid)
        ctx = exercise_context(ex, reveal=False)
        raw = bot._llm(_ctx_text(ctx), _ask_hint()) if serve else None   # gợi ý gốc của mô hình, trước khi lọc
        text, src = bot.hint(ctx)
        leak = leaks(text, ctx["key_values"])
        n_leak += leak
        hints.append({"n": i, "exercise_id": eid, "kc": ex["kc"], "type": ex["type"], "prompt": ex["prompt"],
                      "key": format_key(ex), "hint": text, "source": src, "leak_auto": "y" if leak else "n",
                      "raw_model_hint": raw or "", "raw_leak": "y" if raw and leaks(raw, ctx["key_values"]) else "n",
                      "leak_manual": ""})
        print(f"  gợi ý {i}/{a.n_hint} {ex['kc']} {ex['type']} [{src}] lộ={leak}")
    _write(OUT / "hint.csv", hints)
    info = {"mode": mode, "seed": a.seed, "n_explain": len(rows), "n_hint": len(hints),
            "hint_leaks_after_filter": n_leak,
            "raw_model_hint_leaks": sum(h["raw_leak"] == "y" for h in hints) if serve else None,
            "explain_sources": {s: sum(r["source"] == s for r in rows) for s in ("llm", "template")}}
    (OUT / "run_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(info, ensure_ascii=False, indent=2))
    print(f"Chấm tay: {OUT / 'explain.csv'} (cột correct_ok, kc_ok = y/n), rồi chạy --summarize")
    return 0


def _ctx_text(ctx):
    from src.chat.context import context_text
    return context_text(ctx)


def _ask_hint():
    from src.chat.bot import ASK_HINT
    return ASK_HINT


def _write(path: Path, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8-sig", newline="") as f:     # utf-8-sig: mở bằng Excel không lỗi dấu
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def summarize() -> int:
    def read(name):
        with open(OUT / name, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    ex, hi = read("explain.csv"), read("hint.csv")
    graded = [r for r in ex if r["correct_ok"].strip().lower() in ("y", "n")]
    kc_graded = [r for r in ex if r["kc_ok"].strip().lower() in ("y", "n")]
    res = {"explain_graded": len(graded), "explain_total": len(ex),
           "explain_correct_rate": round(sum(r["correct_ok"].strip().lower() == "y" for r in graded) / len(graded), 3)
           if graded else None,
           "explain_kc_match_rate": round(sum(r["kc_ok"].strip().lower() == "y" for r in kc_graded) / len(kc_graded), 3)
           if kc_graded else None,
           "hint_total": len(hi), "hint_leak_auto": sum(r["leak_auto"] == "y" for r in hi),
           "hint_leak_manual": sum(r["leak_manual"].strip().lower() == "y" for r in hi),
           "hint_manual_checked": sum(r["leak_manual"].strip().lower() in ("y", "n") for r in hi)}
    (OUT / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--serve", help="URL máy phục vụ (mặc định TLCN_SERVE_URL / serve.url)")
    ap.add_argument("--template", action="store_true", help="chỉ dùng câu trả lời mẫu")
    ap.add_argument("--n-explain", type=int, default=40)
    ap.add_argument("--n-hint", type=int, default=20)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--summarize", action="store_true")
    a = ap.parse_args()
    return summarize() if a.summarize else generate(a)


if __name__ == "__main__":
    sys.exit(main())
