"""Ước lượng tham số BKT theo KC từ dữ liệu làm bài thật SLAM 2018 (en_es) (thay cho thử nghiệm với người học thật, vì không có người học).
Chỉ 5 KC map được từ từ loại (src/bkt/slam.py). Ước lượng cực đại hợp lý của BKT chuẩn (src/bkt/slam.fit_kc) thay
pyBKT: bản pyBKT cài được không có phần C++, quá chậm và tràn số với chuỗi dài của dữ liệu này.

    python scripts/fit_bkt_slam.py [--max-users N]

Đọc data/external/slam_2018/en_es.slam.20190204.train (tải qua guestbook Dataverse, không commit). Chia người học
80/20 theo seed; ước lượng prior/learn/guess/slip (không quên) trên 80%; trên 20% còn lại so AUC dự đoán
P(đúng) trước mỗi lần làm giữa tham số ước lượng và tham số đặt tay của ứng dụng (learn, slip của bkt; guess của
dạng `fill` vì người học tự viết từ; prior 0,3). Ghi data/processed/bkt_slam/fit.json và in khối `bkt_estimated`
để chép vào config/settings.yaml (chỉ người học giả của mô phỏng dùng; ứng dụng giữ tham số đặt tay).
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.bkt import slam  # noqa: E402
from src.config import load_settings  # noqa: E402

TRAIN = ROOT / "data" / "external" / "slam_2018" / "en_es.slam.20190204.train"
OUT = ROOT / "data" / "processed" / "bkt_slam" / "fit.json"
SEED, TEST_FRACTION, HAND_PRIOR = 20261220, 0.2, 0.3


def user_sequences(df, kc: str) -> list[list[int]]:
    g = df[df.skill_name == kc].sort_values("order_id")
    return [list(s) for _, s in g.groupby("user_id")["correct"]]


def evaluate(df, params: dict[str, dict]) -> dict[str, float | None]:
    out = {}
    for kc, g in df.groupby("skill_name"):
        ys, ps = [], []
        for _, s in g.groupby("user_id"):
            obs = list(s.sort_values("order_id")["correct"])
            ys += obs
            ps += slam.forward(obs, params[kc])
        out[kc] = slam.auc(ys, ps)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--max-users", type=int, help="chỉ dùng N người học đầu (thử nhanh)")
    a = ap.parse_args(argv)
    if not TRAIN.exists():
        print(f"Không thấy {TRAIN.relative_to(ROOT)}: tải data_en_es.tar.gz (Dataverse doi:10.7910/DVN/8SWHNO) và giải nén.")
        return 1
    t0 = time.time()
    df = slam.sequences(slam.parse(TRAIN))
    users = sorted(df.user_id.unique())
    if a.max_users:
        users = users[:a.max_users]
        df = df[df.user_id.isin(users)]
    tr_users, te_users = slam.split_users(users, TEST_FRACTION, SEED)
    train, test = df[df.user_id.isin(tr_users)], df[df.user_id.isin(te_users)]
    print(f"{len(df)} lượt làm (5 KC), {len(users)} người học; train {len(train)}, test {len(test)} "
          f"({time.time() - t0:.0f} s đọc)", flush=True)
    fit = {}
    for kc in sorted(train.skill_name.unique(), key=lambda k: int(k[1:])):
        t1 = time.time()
        fit[kc] = slam.fit_kc(user_sequences(train, kc), seed=SEED)
        print(f"  {kc}: {fit[kc]} ({time.time() - t1:.0f} s)", flush=True)
    bkt = load_settings()["bkt"]
    hand = {kc: {"prior": HAND_PRIOR, "learn": bkt["learn"], "guess": bkt["guess"]["fill"], "slip": bkt["slip"]}
            for kc in fit}
    hand_prior = {kc: {**hand[kc], "prior": fit[kc]["prior"]} for kc in fit}
    auc_fit, auc_hand, auc_hand_prior = evaluate(test, fit), evaluate(test, hand), evaluate(test, hand_prior)
    res = {"source": "Duolingo SLAM 2018 en_es train (CC BY-NC 4.0)", "seed": SEED, "test_fraction": TEST_FRACTION,
           "n_users": len(users), "n_train_users": len(tr_users), "n_test_users": len(te_users),
           "hand_set": {"prior": HAND_PRIOR, "learn": bkt["learn"], "guess(fill)": bkt["guess"]["fill"],
                        "slip": bkt["slip"]},
           "method": "cực đại hợp lý BKT chuẩn (Nelder–Mead trên không gian sigmoid, 4 điểm khởi đầu; guess, slip < 0,5)",
           "kcs": {kc: {**{k: round(v, 4) for k, v in fit[kc].items()},
                        "n_attempts_train": int((train.skill_name == kc).sum()),
                        "n_attempts_test": int((test.skill_name == kc).sum()),
                        "correct_rate_train": round(float(train[train.skill_name == kc].correct.mean()), 4),
                        "auc_test_fitted": auc_fit[kc], "auc_test_hand_set": auc_hand[kc],
                        "auc_test_hand_set_fitted_prior": auc_hand_prior[kc]}
                   for kc in sorted(fit, key=lambda k: int(k[1:]))},
           "seconds": round(time.time() - t0)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))
    print("\nKhối cho config/settings.yaml:\nbkt_estimated:")
    for kc, v in res["kcs"].items():
        print(f"  {kc}: {{prior: {v['prior']}, learn: {v['learn']}, guess: {v['guess']}, slip: {v['slip']}, "
              f"n_attempts: {v['n_attempts_train']}}}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
