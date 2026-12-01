"""Chẩn đoán: bài viết -> score() -> init_mastery() -> lưu essay + mastery cho một người dùng (ngày 5).
MR1: nếu có máy phục vụ (serve.url / TLCN_SERVE_URL / --serve) thì chấm DeBERTa trên máy đó và chẩn đoán lỗi
theo KC bằng Qwen + ERRANT, điều chỉnh mastery từng KC (src/diagnosis/service.py).

Chạy từ thư mục project:
    python scripts/diagnose.py --user u1 --file bai_viet.txt [--prompt "Đề bài"] [--serve URL] [--no-kc]
    python scripts/diagnose.py --ellipse-demo     # 5 bài eval ELLIPSE có điểm khác nhau rõ rệt
Chế độ demo chỉ lấy bài thuộc tập eval 10% (mô hình chưa thấy khi huấn luyện), chọn theo phân vị
5/25/50/75/95% của điểm trung bình người chấm, lưu cho người dùng "ellipse-<mã bài>".
"""
import argparse
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.bkt.store import save_diagnosis  # noqa: E402
from src.config import db_path, load_criteria, load_env, load_kcs, load_settings  # noqa: E402
from src.db import connect, create_schema  # noqa: E402
from src.scoring.model import get_scorer, weak_criteria  # noqa: E402

ELLIPSE = ROOT / "data" / "raw" / "ellipse" / "ELLIPSE_Final_github_train.csv"
QUANTILES = [0.05, 0.25, 0.5, 0.75, 0.95]


def diagnose(con, user_id: str, text: str, prompt: str | None = None, serve=None,
             kc: bool = True) -> tuple[dict, dict, list, dict | None]:
    """serve: ServeModels (máy phục vụ) hoặc None (DeBERTa trên máy, không chẩn đoán KC)."""
    scorer = serve.scorer if serve else get_scorer()
    scores = scorer.score(text)
    diag = None
    if serve and kc:
        from src.diagnosis.service import diagnose_essay
        diag = diagnose_essay(text, scores, serve.corrector)
    _, mastery = save_diagnosis(con, user_id, text, scores, prompt=prompt,
                                mastery=diag["mastery"] if diag else None, diag=diag)
    thresholds = scorer.goal_thresholds or get_scorer().goal_thresholds
    return scores, mastery, weak_criteria(scores, thresholds), diag


def print_one(user_id: str, scores: dict, mastery: dict, weak: list, truth: dict | None = None) -> None:
    crit = load_criteria()
    by_crit = {c: [k["code"] for k in load_kcs() if k["criterion"] == c] for c in crit}
    print(f"\n{user_id}" + (f" — điểm thật TB {np.mean(list(truth.values())):.2f}" if truth else ""))
    print(f"  {'tiêu chí':12} {'thật':>5} {'dự đoán':>8}  mastery KC")
    for c in crit:
        t = f"{truth[c]:5.1f}" if truth else "    -"
        ks = ", ".join(f"{k} {mastery[k]:.2f}" for k in by_crit[c])
        print(f"  {c:12} {t} {scores[c]:8.2f}  {ks}{'   <- yếu' if c in weak else ''}")


def ellipse_demo(con) -> int:
    crit = load_criteria()
    model_dir = ROOT / load_settings()["scoring"]["model_dir"]
    ids = pd.read_csv(model_dir / "eval_ids.csv", dtype=str)["text_id"].str.lstrip("0")
    df = pd.read_csv(ELLIPSE, dtype={"text_id_kaggle": str})
    df["key"] = df["text_id_kaggle"].str.lstrip("0")          # ELLIPSE mất số 0 đầu ở mã toàn chữ số
    ev = df[df["key"].isin(set(ids))].copy()
    ev["mean"] = ev[[c.capitalize() for c in crit]].mean(axis=1)
    ev = ev.sort_values("mean").reset_index(drop=True)
    picks = ev.iloc[[int(q * (len(ev) - 1)) for q in QUANTILES]]

    rows = []
    for _, r in picks.iterrows():
        truth = {c: float(r[c.capitalize()]) for c in crit}
        user = f"ellipse-{r['text_id_kaggle']}"
        scores, mastery, weak, _ = diagnose(con, user, r["full_text"], prompt=r.get("prompt"))
        print_one(user, scores, mastery, weak, truth)
        rows.append((r["mean"], np.mean(list(scores.values())), np.mean(list(mastery.values())), scores, mastery))

    print("\nKiểm tra:")
    print("  điểm thật TB | điểm dự đoán TB | mastery TB")
    for t, s, m, *_ in rows:
        print(f"  {t:12.2f} | {s:15.2f} | {m:10.2f}")
    ok_order = all(rows[i][2] <= rows[i + 1][2] + 1e-9 for i in range(len(rows) - 1))
    ok_low = True
    by_crit = {c: [k["code"] for k in load_kcs() if k["criterion"] == c] for c in crit}
    for *_, scores, mastery in rows:
        lo, hi = min(scores, key=scores.get), max(scores, key=scores.get)
        ok_low &= all(mastery[a] <= mastery[b] for a in by_crit[lo] for b in by_crit[hi])
    print(f"  mastery TB tăng theo điểm thật: {'có' if ok_order else 'KHÔNG'}")
    print(f"  KC của tiêu chí điểm thấp nhất có mastery thấp hơn KC của tiêu chí cao nhất: {'có' if ok_low else 'KHÔNG'}")
    return 0 if ok_low else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user")
    ap.add_argument("--file")
    ap.add_argument("--prompt")
    ap.add_argument("--ellipse-demo", action="store_true")
    ap.add_argument("--serve", help="URL máy phục vụ (notebooks/model_serve.ipynb); mặc định serve.url / TLCN_SERVE_URL")
    ap.add_argument("--no-kc", action="store_true", help="không chẩn đoán lỗi theo KC dù có máy phục vụ")
    a = ap.parse_args()
    load_env()                                    # TLCN_SERVE_URL, TLCN_SERVE_KEY, TLCN_DB trong .env

    con = connect(db_path())
    create_schema(con)
    if a.ellipse_demo:
        return ellipse_demo(con)
    if not (a.user and a.file):
        ap.error("cần --user và --file, hoặc --ellipse-demo")
    text = Path(a.file).read_text(encoding="utf-8")
    from src.diagnosis.service import serve_from_config
    if a.serve:
        os.environ["TLCN_SERVE_URL"] = a.serve
    serve = serve_from_config()
    scores, mastery, weak, diag = diagnose(con, a.user, text, a.prompt, serve=serve, kc=not a.no_kc)
    print_one(a.user, scores, mastery, weak)
    if diag:
        print(f"
Chẩn đoán KC ({diag['n_words']} từ, {diag['seconds']} giây): lỗi/100 từ "
              + ", ".join(f"{k} {v:.2f}" for k, v in sorted(diag["rates"].items(), key=lambda x: int(x[0][1:]))))
        print("  KC được điều chỉnh (precision >= ngưỡng): "
              + (", ".join(f"{k} {diag['mastery_deberta'][k]:.2f} -> {diag['mastery'][k]:.2f}" for k in diag["adjusted"])
                 or "không có"))
    else:
        print("
(Không chẩn đoán KC: chưa cấu hình máy phục vụ hoặc dùng --no-kc.)")
    print(f"\nĐã lưu essay và mastery cho {a.user} vào {db_path()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
