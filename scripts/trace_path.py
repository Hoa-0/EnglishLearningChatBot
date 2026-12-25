"""In vết lộ trình và thống kê S-Agent với người học giả lập (ngày 7, bước 5–6).

Chạy từ thư mục project (luôn chạy trên BẢN SAO tạm của data/app.db, không ghi attempt vào DB thật):
    python scripts/trace_path.py                         # 1 người học ELLIPSE ngẫu nhiên, đúng 60%
    python scripts/trace_path.py --scores 3.5 3.5 3.5 3.5 2.5 3.5 --accuracy 0.3 --seed 4
    python scripts/trace_path.py --no-s                  # bản bỏ S-Agent (ablation)
    python scripts/trace_path.py --stats 200             # số nhánh S trên 200 người học ELLIPSE
Thứ tự --scores: cohesion syntax vocabulary phraseology grammar conventions.
"""
import argparse
import random
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.bank.answers import right_answer, wrong_answer  # noqa: E402
from src.bkt.store import save_diagnosis  # noqa: E402
from src.config import db_path, load_criteria, load_settings  # noqa: E402
from src.db import connect  # noqa: E402
from src.planner.goals import select_goals  # noqa: E402
from src.planner.path import ExerciseBank, run_path  # noqa: E402
from src.scoring.mastery import init_mastery  # noqa: E402

ELLIPSE = ROOT / "data" / "raw" / "ellipse" / "ELLIPSE_Final_github_train.csv"


def learner(accuracy: float, rng: random.Random):
    return lambda e: right_answer(e) if rng.random() < accuracy else wrong_answer(e)


def ellipse_scores(n: int, seed: int) -> list[dict]:
    crit = load_criteria()
    df = pd.read_csv(ELLIPSE).sample(n, random_state=seed)
    return [{c: float(r[c.capitalize()]) for c in crit} for _, r in df.iterrows()]


def print_trace(trace: list[dict], scores: dict, goals: list[str]) -> None:
    print("Điểm:", ", ".join(f"{c} {s:.1f}" for c, s in scores.items()))
    print("KC mục tiêu:", ", ".join(goals) or "(không có)")
    print(f"\n{'bước':>4} {'KC':4} {'tác tử':6} {'dạng':6} {'độ khó':>6} {'đúng':>5} {'trước':>6} {'sau':>6} {'tăng':>7}")
    for t in trace:
        print(f"{t['step']:4} {t['kc']:4} {t['agent']:6} {t['type']:6} {t['difficulty']:6.2f} "
              f"{'đúng' if t['correct'] else 'sai':>5} {t['before']:6.3f} {t['after']:6.3f} {t['after'] - t['before']:+7.3f}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scores", type=float, nargs=6)
    ap.add_argument("--accuracy", type=float, default=0.6)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--no-s", action="store_true")
    ap.add_argument("--stats", type=int, default=0)
    a = ap.parse_args()

    cfg = load_settings()
    if a.no_s:
        cfg["planner"] = dict(cfg["planner"], use_s_agent=False)
    tmp = Path(tempfile.mkdtemp()) / "trace.db"
    shutil.copy(db_path(), tmp)
    con = connect(tmp)
    try:
        bank = ExerciseBank.from_db(con)
        rng = random.Random(a.seed)
        if a.stats:
            branches, lens = Counter(), []
            for i, scores in enumerate(ellipse_scores(a.stats, a.seed)):
                save_diagnosis(con, f"s{i}", "x " * 200, scores)
                tr = run_path(con, f"s{i}", learner(a.accuracy, rng), seed=i, bank=bank, settings=cfg)
                n_s = sum(1 for j, t in enumerate(tr) if t["agent"] == "S" and (j == 0 or tr[j - 1]["agent"] != "S"))
                branches[n_s] += 1
                lens.append(len(tr))
            n = sum(branches.values())
            mean = sum(k * v for k, v in branches.items()) / n
            print(f"{n} người học ELLIPSE, đúng {a.accuracy:.0%}, τ = {cfg['planner']['tau']}, "
                  f"S-Agent {'tắt' if a.no_s else 'bật'}")
            print(f"  số nhánh S trong một lộ trình: {dict(sorted(branches.items()))}  (trung bình {mean:.2f})")
            print(f"  độ dài lộ trình trung bình: {sum(lens) / n:.1f}")
            return 0
        scores = dict(zip(load_criteria(), a.scores)) if a.scores else ellipse_scores(1, a.seed)[0]
        save_diagnosis(con, "demo", "x " * 200, scores)
        _, goals = select_goals(scores, init_mastery(scores), settings=cfg, correct={})
        print_trace(run_path(con, "demo", learner(a.accuracy, rng), seed=a.seed, bank=bank, settings=cfg),
                    scores, goals)
        return 0
    finally:
        con.close()
        shutil.rmtree(tmp.parent, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
