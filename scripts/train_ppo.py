"""MR2 · Huấn luyện MaskablePPO cho P-Agent và so với 4 chính sách ngày 9, trong MỘT lệnh (seed cố định):

    python scripts/train_ppo.py            # 5 seed × rl.total_timesteps bước, rồi đánh giá trên tập kiểm tra
    python scripts/train_ppo.py --quick    # chạy nhỏ để thử (2 seed, ít bước, 60 người học kiểm tra)
    python scripts/train_ppo.py --eval-only   # bỏ huấn luyện, đánh giá các mô hình đã lưu

Thiết kế: khối `rl` trong config/settings.yaml (chốt trước khi chạy). Người học = điểm 6 tiêu chí của các bài viết
ELLIPSE, chia theo bài viết (rl.split_seed, rl.test_fraction): huấn luyện CHỈ trên tập huấn luyện, đánh giá CHỈ trên
tập kiểm tra. Đánh giá dùng đúng `simulate()` của ngày 9 (cùng người học, cùng common random numbers theo
(seed, người học)): với mỗi seed huấn luyện n, chạy 5 chính sách với seed mô phỏng n, PPO dùng mô hình seed n.
Mốc số bước: các mốc của sim.steps không vượt planner.path_length (5, 10) — PPO chỉ được huấn luyện tới path_length.
Kịch bản σ: "rmse200" (chính, cũng là σ của phần thưởng khi huấn luyện) và "sigma0.2" (lạc quan).

Ghi ra:
    <rl.model_dir>/seed{n}.zip                  (v1: models/ppo, v2: models/ppo_v2)
    <rl.out_dir>/learning_curve.{csv,png}       (v1: data/processed/rl, v2: data/processed/rl_v2)   phần thưởng trung bình (E_p quan sát) theo số bước huấn luyện
    <rl.out_dir>/{results,summary,ttest}.csv
Tất định: mỗi seed huấn luyện trong một tiến trình riêng, torch 1 luồng, seed cho SB3 (random/numpy/torch/env).
"""
import argparse
import hashlib
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import db_path, load_criteria, load_settings  # noqa: E402
from src.db import connect  # noqa: E402
from src.kc.graph import SkillGraph  # noqa: E402
from src.planner.path import ExerciseBank  # noqa: E402
from src.rl.env import split_ids  # noqa: E402
from src.sim.runner import POLICIES_RL, simulate  # noqa: E402

ELLIPSE = ROOT / "data" / "raw" / "ellipse" / "ELLIPSE_Final_github_train.csv"
ID_COL = "text_id_kaggle"
LABEL = {"random": "Ngẫu nhiên", "fixed": "Thứ tự cố định", "knowlp_no_s": "KnowLP bỏ S-Agent",
         "knowlp": "KnowLP đầy đủ", "ppo": "PPO (P-Agent học)"}
QUICK = {"timesteps": 4096, "seeds": 2, "n_test": 60}   # chỉ cho --quick (thử nhanh), không dùng cho kết quả


def split_learners(cfg: dict) -> tuple[list[dict], list[dict]]:
    crit = load_criteria()
    df = pd.read_csv(ELLIPSE, dtype={ID_COL: str})
    df[ID_COL] = df[ID_COL].str.lstrip("0")
    rl = cfg["rl"]
    train_ids, test_ids = split_ids(df[ID_COL], rl["test_fraction"], rl["split_seed"])
    by_id = df.set_index(ID_COL)

    def scores(ids):
        return [{c: float(by_id.at[i, c.capitalize()]) for c in crit} for i in ids]
    return scores(train_ids), scores(test_ids)


def load_bank() -> ExerciseBank:
    con = connect(db_path())
    try:
        return ExerciseBank.from_db(con)
    finally:
        con.close()


def train_one(seed: int, timesteps: int, model_dir: str) -> list[dict]:
    """Một lần huấn luyện (chạy trong tiến trình riêng). Trả về đường học theo từng rollout."""
    import torch
    from sb3_contrib import MaskablePPO
    from stable_baselines3.common.callbacks import BaseCallback
    from stable_baselines3.common.monitor import Monitor

    from src.rl.env import KnowLPEnv

    torch.set_num_threads(1)
    cfg = load_settings()
    rl = cfg["rl"]
    train, _ = split_learners(cfg)
    env = Monitor(KnowLPEnv(train, load_bank(), SkillGraph(), cfg))

    class Curve(BaseCallback):
        def __init__(self):
            super().__init__()
            self.buf, self.rows = [], []

        def _on_step(self) -> bool:
            for info in self.locals["infos"]:
                if "episode" in info:
                    self.buf.append(info["episode"]["r"])
            return True

        def _on_rollout_end(self) -> None:
            if self.buf:
                self.rows.append({"seed": seed, "timesteps": self.num_timesteps,
                                  "mean_reward": float(np.mean(self.buf)), "n_episodes": len(self.buf)})
            self.buf = []

    model = MaskablePPO("MlpPolicy", env, learning_rate=rl["learning_rate"], clip_range=rl["clip_range"],
                        n_steps=rl["n_steps"], batch_size=rl["batch_size"], gamma=rl["gamma"],
                        seed=seed, device="cpu", verbose=0)
    cb = Curve()
    t0 = time.time()
    model.learn(total_timesteps=timesteps, callback=cb)
    Path(model_dir).mkdir(parents=True, exist_ok=True)
    model.save(str(Path(model_dir) / f"seed{seed}.zip"))
    print(f"  seed {seed}: huấn luyện xong {timesteps} bước trong {time.time() - t0:.0f} s", flush=True)
    return cb.rows


def plot_curve(curve: pd.DataFrame, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for seed, d in curve.groupby("seed"):
        ax.plot(d["timesteps"], d["mean_reward"], lw=0.7, alpha=0.4, label=f"seed {seed}")
    mean = curve.groupby("timesteps")["mean_reward"].mean()
    ax.plot(mean.index, mean.rolling(5, min_periods=1).mean(), color="black", lw=2,
            label="trung bình 5 seed (trung bình trượt 5 rollout)")
    ax.set_xlabel("Số bước huấn luyện (quyết định của P-Agent)")
    ax.set_ylabel("Phần thưởng trung bình / tập (E_p quan sát)")
    ax.set_title("Đường học MaskablePPO — tập huấn luyện ELLIPSE, σ = RMSE bản 200 từ", fontsize=10)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    per_seed = (df.groupby(["scenario", "policy", "steps", "seed"])
                .agg(e_p_obs=("e_p_obs", "mean"), e_p_true=("e_p_true", "mean"), n_done=("n_done", "mean"),
                     n_s=("n_s", "mean")).reset_index())
    out = (per_seed.groupby(["scenario", "policy", "steps"])
           .agg(e_p_obs_mean=("e_p_obs", "mean"), e_p_obs_sd_seed=("e_p_obs", "std"),
                e_p_true_mean=("e_p_true", "mean"), e_p_true_sd_seed=("e_p_true", "std"),
                n_done_mean=("n_done", "mean"), n_s_mean=("n_s", "mean")).reset_index())
    out["policy"] = pd.Categorical(out["policy"], POLICIES_RL)
    return out.sort_values(["scenario", "steps", "policy"]).round(4)


def ttests(df: pd.DataFrame) -> pd.DataFrame:
    """t-test ghép cặp theo (seed, người học): PPO so với từng chính sách khác."""
    rows = []
    for (scen, steps), g in df.groupby(["scenario", "steps"]):
        for metric in ("e_p_obs", "e_p_true"):
            wide = g.pivot_table(index=["seed", "learner"], columns="policy", values=metric)
            for other in POLICIES_RL[:-1]:
                pair = wide[["ppo", other]].dropna()
                diff = pair["ppo"] - pair[other]
                t, p = stats.ttest_rel(pair["ppo"], pair[other])
                rows.append({"scenario": scen, "steps": steps, "metric": metric, "vs": other, "n": len(pair),
                             "mean_diff": round(diff.mean(), 4), "t": round(t, 3), "p": float(f"{p:.3g}")})
    return pd.DataFrame(rows)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--eval-only", action="store_true")
    ap.add_argument("--jobs", type=int, default=4, help="số tiến trình huấn luyện song song (không đổi kết quả)")
    a = ap.parse_args()

    cfg = load_settings()
    rl, crit = cfg["rl"], load_criteria()
    seeds = rl["train_seeds"][:QUICK["seeds"]] if a.quick else rl["train_seeds"]
    timesteps = QUICK["timesteps"] if a.quick else rl["total_timesteps"]
    suffix = "_quick" if a.quick else ""
    model_dir = ROOT / (rl.get("model_dir", "models/ppo") + suffix)          # v2: models/ppo_v2 (v1 giữ ở models/ppo)
    out = ROOT / (rl.get("out_dir", "data/processed/rl") + suffix)
    out.mkdir(parents=True, exist_ok=True)

    train, test = split_learners(cfg)
    if a.quick:
        test = test[:QUICK["n_test"]]
    print(f"Người học: {len(train)} huấn luyện, {len(test)} kiểm tra (chia theo bài viết, seed {rl['split_seed']})")

    t0 = time.time()
    if not a.eval_only:
        with ProcessPoolExecutor(max_workers=min(a.jobs, len(seeds))) as ex:
            futs = [ex.submit(train_one, s, timesteps, str(model_dir)) for s in seeds]
            curve = pd.DataFrame([r for f in futs for r in f.result()])
        curve.to_csv(out / "learning_curve.csv", index=False)
        plot_curve(curve, out / "learning_curve.png")
        print(f"Huấn luyện: {time.time() - t0:.0f} s")
        mean = curve.groupby("timesteps")["mean_reward"].mean()
        k = max(1, len(mean) // 10)
        print(f"Đường học (trung bình seed): 10% rollout đầu {mean.iloc[:k].mean():.4f}, "
              f"10% giữa-cuối {mean.iloc[-2 * k:-k].mean():.4f}, 10% cuối {mean.iloc[-k:].mean():.4f}")

    from src.rl.env import load_model
    graph, bank = SkillGraph(), load_bank()
    steps = [s for s in cfg["sim"]["steps"] if s <= cfg["planner"]["path_length"]]
    sigmas = {"rmse200": cfg["scoring"]["eval"]["rmse_200w"],
              "sigma0.2": {c: cfg["sim"]["sigma_optimistic"] for c in crit}}
    rows = []
    for seed in seeds:
        cfg_s = dict(cfg, rl=dict(rl, model=load_model(str(model_dir / f"seed{seed}.zip"))))
        for scen, sigma in sigmas.items():
            for pol in POLICIES_RL:
                for r in simulate(pol, test, bank, graph, cfg_s, sigma, steps, seed):
                    r.pop("start_obs")
                    rows.append({"scenario": scen, **r})
        print(f"  đánh giá seed {seed}: xong ({time.time() - t0:.0f} s)")
    df = pd.DataFrame(rows)
    df.to_csv(out / "results.csv", index=False)
    summary = summarize(df)
    summary.to_csv(out / "summary.csv", index=False)
    tt = ttests(df)
    tt.to_csv(out / "ttest.csv", index=False)

    digest = hashlib.sha256((out / "results.csv").read_bytes()).hexdigest()[:16]
    pd.set_option("display.width", 160)
    print(f"\n{len(df)} dòng, {time.time() - t0:.0f} s. SHA-256(results.csv) = {digest}")
    show = summary.copy()
    show["policy"] = show["policy"].map(LABEL)
    print("\nE_p trên tập kiểm tra (độ lệch chuẩn theo seed):")
    print(show.to_string(index=False))
    print("\nt-test ghép cặp PPO − chính sách khác:")
    print(tt.to_string(index=False))
    print(f"\nĐã ghi vào {out} và {model_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
