"""Đánh giá bước chấm mục tiêu giao tiếp trên 10 hội thoại soạn trước.

    python scripts/eval_talk_goals.py --serve [--set v1|v2]

v1 (data/curated/talk_goal_eval.yaml): bộ đầu; kết quả lần chạy đầu (trước luật "lời đáp suông") ở
data/processed/talk_goal_eval/v1_before_ack_rule.json. Luật được chọn sau khi xem v1, nên v1 không còn đo độc lập.
v2 (talk_goal_eval_v2.yaml, mặc định): 10 ca mới soạn trước khi chạy — độc lập với kết quả chạy, nhưng người soạn đã
biết luật khi gắn nhãn (không độc lập với luật).
Gọi đúng hàm chấm của ứng dụng (src/chat/talk_goals.judge) qua máy phục vụ, so với nhãn soạn trước. Không ghi DB.
Ghi .local/talk_goal_eval/<set>.csv (từng việc) và data/processed/talk_goal_eval/<set>.json.
Ngưỡng (chốt trước khi chạy): khớp nhãn >= 85% và không quá 1 việc "chưa làm mà chấm đạt".
"""
import argparse
import csv
import json
import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import config  # noqa: E402
from src.chat import roleplay as rp  # noqa: E402
from src.chat import talk_goals as tg  # noqa: E402

SETS = {"v1": ROOT / "data" / "curated" / "talk_goal_eval.yaml",
        "v2": ROOT / "data" / "curated" / "talk_goal_eval_v2.yaml"}
OUT_CSV = ROOT / ".local" / "talk_goal_eval"
OUT_JSON = ROOT / "data" / "processed" / "talk_goal_eval"
THRESHOLDS = {"min_accuracy": 0.85, "max_false_pass": 1}


def load_cases(path: Path = SETS["v1"]) -> list[dict]:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))["cases"]


def score(rows: list[dict], th: dict) -> dict:
    n = len(rows)
    agree = sum(r["gold"] == r["pred"] for r in rows)
    fp = sum(not r["gold"] and r["pred"] for r in rows)
    ff = sum(r["gold"] and not r["pred"] for r in rows)
    acc = agree / n if n else 0.0
    return {"n": n, "agree": agree, "accuracy": acc, "false_pass": fp, "false_fail": ff, "thresholds": th,
            "passed": acc >= th["min_accuracy"] and fp <= th["max_false_pass"]}


def run(llm, cases: list[dict], situations: dict, settings: dict) -> tuple[list[dict], dict]:
    rows = []
    for c in cases:
        turns = [{"role": r, "text": t, "side": 0} for r, t in c["turns"]]
        got = tg.judge(llm, situations[c["situation"]], turns, settings)
        for g in got:
            rows.append({"case": c["id"], "situation": c["situation"], "goal": g["id"], "gold": c["gold"][g["id"]],
                         "pred": g["achieved"], "evidence": g["evidence"] or ""})
    return rows, score(rows, THRESHOLDS)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--serve", action="store_true", help="dùng máy phục vụ (TLCN_SERVE_URL) — bắt buộc")
    ap.add_argument("--set", choices=sorted(SETS), default="v2")
    a = ap.parse_args(argv)
    if not a.serve:
        print("Cần --serve: bước chấm dùng Qwen trên máy phục vụ.")
        return 1
    for k, v in config.load_env().items():
        os.environ.setdefault(k, v)
    from src.diagnosis.service import serve_from_config
    serve = serve_from_config()
    if serve is None:
        print("Chưa cấu hình máy phục vụ (TLCN_SERVE_URL).")
        return 1
    settings = config.load_settings()
    rows, summary = run(serve.chat, load_cases(SETS[a.set]), rp.load_situations(settings), settings)
    summary["set"] = a.set
    summary["note"] = {"v1": "nhãn e06 sửa sau khi xem kết quả; chỉ để tham khảo",
                       "v2": "soạn trước khi chạy; người gắn nhãn đã biết luật lời đáp suông"}[a.set]
    OUT_CSV.mkdir(parents=True, exist_ok=True)
    with open(OUT_CSV / f"{a.set}.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, ["case", "situation", "goal", "gold", "pred", "evidence"])
        w.writeheader()
        w.writerows(rows)
    OUT_JSON.mkdir(parents=True, exist_ok=True)
    (OUT_JSON / f"{a.set}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for r in rows:
        if r["gold"] != r["pred"]:
            print(f"  lệch {r['case']} {r['goal']}: nhãn {r['gold']}, chấm {r['pred']} {r['evidence']!r}")
    print(f"Khớp {summary['agree']}/{summary['n']} ({summary['accuracy']:.0%}); chấm đạt sai {summary['false_pass']}, "
          f"chấm chưa sai {summary['false_fail']} -> {'ĐẠT' if summary['passed'] else 'CHƯA ĐẠT'} ngưỡng.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
