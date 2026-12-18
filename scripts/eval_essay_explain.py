"""Đánh giá lời giải thích từng lỗi trên bài viết (nút "Giải thích" của trang phân tích): 40 lỗi, chấm tay.

    python scripts/eval_essay_explain.py --serve        # cần máy phục vụ (TLCN_SERVE_URL): sinh explain.csv
    python scripts/eval_essay_explain.py --summarize    # sau khi chấm tay cột `correct` (1/0): tính tỉ lệ đúng

Lỗi lấy từ chỉnh sửa vàng của W&I dev (data/raw/wi+locness/json/*.dev.json, chỉ đọc), gán KC bằng ERRANT như ứng
dụng; chọn cân theo KC (seed cố định). Ngữ cảnh dựng giống hệt endpoint giải thích (câu gốc, câu đã áp chỉnh sửa đó).
Kết quả là dữ liệu dẫn xuất Cambridge nên ghi vào .local/essay_explain_eval/ (không công bố). So với lời giải thích
bài luyện của trợ lý (MR6: 62,5% đúng trên 40 mẫu).
"""
import argparse
import csv
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / ".local" / "essay_explain_eval"
MR6_RATE = 0.625
FIELDS = ["id", "kc", "sentence", "orig", "correction", "template", "llm", "correct", "note"]


def _kc_key(code: str):
    return int(code[1:]) if code[1:].isdigit() else 10 ** 6


def select_edits(essays: list[dict], n: int, seed: int) -> list[dict]:
    """Chọn n chỉnh sửa có KC, lần lượt qua các KC (K1, K2, ...); KC hết lỗi thì các KC còn lại bù vào."""
    rng = random.Random(seed)
    by_kc = defaultdict(list)
    for es in essays:
        for i, e in enumerate(es["edits"]):
            if e.get("kc"):
                by_kc[e["kc"]].append({"essay_id": es["id"], "index": i, "kc": e["kc"], "text": es["text"],
                                       "edit": e})
    pools = []
    for kc in sorted(by_kc, key=_kc_key):
        items = by_kc[kc]
        rng.shuffle(items)
        pools.append(items)
    out = []
    while len(out) < n and any(pools):
        for pool in pools:
            if pool and len(out) < n:
                out.append(pool.pop())
    return out


def summarize(rows: list[dict]) -> dict:
    graded = [r for r in rows if (r.get("correct") or "").strip() in ("0", "1")]
    by_kc = defaultdict(lambda: {"n": 0, "correct": 0})
    for r in graded:
        by_kc[r["kc"]]["n"] += 1
        by_kc[r["kc"]]["correct"] += int(r["correct"].strip())
    n, ok = len(graded), sum(v["correct"] for v in by_kc.values())
    return {"n": n, "correct": ok, "rate": ok / n if n else None, "ungraded": len(rows) - n,
            "by_kc": dict(sorted(by_kc.items(), key=lambda t: _kc_key(t[0]))), "mr6_rate": MR6_RATE}


def generate(n: int, seed: int, n_essays: int) -> int:
    from scripts.check_error_highlights import _gold_diag, load_dev
    from server.analysis import edit_context
    from src.chat.bot import LLM_LABEL, ChatBot
    from src.config import load_env, load_kcs, load_settings
    from src.diagnosis.service import serve_from_config
    load_env()
    cfg = load_settings()
    serve = serve_from_config(cfg)
    if serve is None:
        print("Cần máy phục vụ: bật notebooks/model_serve.ipynb và đặt TLCN_SERVE_URL.")
        return 1
    essays = [{"id": d["id"], "text": d["text"], "edits": _gold_diag(d["text"], d["gold"])["edits"]}
              for d in load_dev(n_essays, seed)]
    picked = select_edits(essays, n, seed)
    kcs = {k["code"]: k for k in load_kcs()}
    bot = ChatBot(llm=serve.chat, cfg=cfg)
    OUT.mkdir(parents=True, exist_ok=True)
    errors = 0
    with open(OUT / "explain.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        for i, p in enumerate(picked, 1):
            ctx = edit_context(p["text"], p["edit"], kcs)
            text, src = bot.explain_essay(ctx)
            errors += src != "llm"
            llm = text.split(LLM_LABEL, 1)[1].strip() if src == "llm" else ""
            w.writerow({"id": f"{p['essay_id']}#{p['index']}", "kc": p["kc"], "sentence": ctx["sentence"],
                        "orig": ctx["orig"], "correction": ctx["correction"],
                        "template": text.split(LLM_LABEL, 1)[0].strip(), "llm": llm, "correct": "", "note": ""})
            print(f"  {i}/{len(picked)} {p['kc']}" + ("" if src == "llm" else f"  (Qwen lỗi: {bot.last_error})"),
                  flush=True)
    (OUT / "run_info.json").write_text(json.dumps({"n": len(picked), "seed": seed, "n_essays": n_essays,
                                                   "llm_failures": errors}, indent=2), encoding="utf-8")
    print(f"Chấm tay {OUT / 'explain.csv'}: cột correct = 1 (giải thích đúng) / 0, rồi chạy --summarize.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--serve", action="store_true", help="sinh lời giải thích bằng Qwen trên máy phục vụ")
    ap.add_argument("--summarize", action="store_true")
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--essays", type=int, default=150, help="số bài W&I dev dùng làm nguồn lỗi")
    a = ap.parse_args(argv)
    if a.summarize:
        with open(OUT / "explain.csv", encoding="utf-8-sig", newline="") as f:
            res = summarize(list(csv.DictReader(f)))
        (OUT / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        rate = "chưa chấm" if res["rate"] is None else f"{res['rate']:.1%}"
        print(f"Đúng {res['correct']}/{res['n']} = {rate} (MR6, bài luyện: {MR6_RATE:.1%}); chưa chấm {res['ungraded']}.")
        for kc, v in res["by_kc"].items():
            print(f"  {kc}: {v['correct']}/{v['n']}")
        return 0
    if a.serve:
        return generate(a.n, a.seed, a.essays)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
