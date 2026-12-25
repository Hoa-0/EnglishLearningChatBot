"""Cải tiến planner cho triển khai — huấn luyện PPO v3 và đánh giá trong MỘT lệnh (thiết kế: khối `improve`):

    python scripts/run_improve.py                 # huấn luyện PPO v3 (5 seed) rồi đánh giá
    python scripts/run_improve.py --eval-only     # bỏ huấn luyện, dùng models/ppo_v3/
    python scripts/run_improve.py --quick         # thử nhanh (ít bước huấn luyện, 50 người học, 2 seed)

Đánh giá: giao thức MR5 (mọi chính sách làm đúng N bài, ôn chung cho chính sách nào dừng) trên TẬP KIỂM TRA MR2;
chính sách random, fixed, knowlp, knowlp_g, ppo_v3; seed mô phỏng n dùng models/ppo_v3/seed{n}.zip.
Kịch bản: rmse200 (chính), sigma0.2, và độ bền rmse200 với bộ mô phỏng prereq_learn_factor 0.3 / 1.0
(planner không đổi, PPO không huấn luyện lại). Ghi vào data/processed/improve/:
    learning_curve.{csv,png}  results.csv  summary.csv  ttest.csv  ci_learner.csv  ep_by_budget.png
ci_learner.csv: KnowLP-G trừ từng chính sách khác, E_p thật trung bình qua các seed cho MỖI người học, khoảng tin cậy
95% (t) theo người học.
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

from scripts.train_ppo import load_bank, split_learners  # noqa: E402
from src.config import load_criteria, load_settings  # noqa: E402
from src.sim.learner import learner_bkt_from  # noqa: E402
from src.kc.graph import SkillGraph  # noqa: E402
from src.sim.runner import POLICIES_IMPROVE, simulate  # noqa: E402

LABEL = {"random": "Ngẫu nhiên", "fixed": "Thứ tự cố định", "knowlp": "KnowLP (luật, ngày 9)",
         "knowlp_g": "KnowLP-G (lợi ích kỳ vọng)", "greedy_nograph": "Tham lam không dùng đồ thị",
         "ppo_v3": "PPO v3"}
STYLE = {"random": ("#9e9e9e", "o", ":"), "fixed": ("#f0a030", "s", "--"), "knowlp": ("#d9534f", "D", "-."),
         "knowlp_g": ("#1f6fd1", "^", "-"), "greedy_nograph": ("#7b4fb8", "P", "--"),
         "ppo_v3": ("#2e9e5b", "v", "-")}
SCENARIOS = {"rmse200": ("rmse200", None), "sigma0.2": ("sigma0.2", None),
             "robust_pf0.3": ("rmse200", 0.3), "robust_pf1.0": ("rmse200", 1.0)}
QUICK = {"timesteps": 8192, "seeds": 2, "n_test": 50}


def train_one(seed: int, timesteps: int, model_dir: str) -> list[dict]:
    import torch
    from sb3_contrib import MaskablePPO
    from stable_baselines3.common.callbacks import BaseCallback
    from stable_baselines3.common.monitor import Monitor

    from src.rl.env_v3 import KnowLPEnvV3

    torch.set_num_threads(1)
    cfg = load_settings()
    rl = cfg["rl"]
    train, _ = split_learners(cfg)
    env = Monitor(KnowLPEnvV3(train, load_bank(), SkillGraph(), cfg))

    class Curve(BaseCallback):
        def __init__(self):
            super().__init__()
            self.buf, self.rows = [], []

        def _on_step(self) -> bool:
            for info in self.locals["infos"]:
                if "e_p_obs" in info and info["e_p_obs"] is not None:
                    self.buf.append(info["e_p_obs"])
            return True

        def _on_rollout_end(self) -> None:
            if self.buf:
                self.rows.append({"seed": seed, "timesteps": self.num_timesteps,
                                  "mean_e_p_obs": float(np.mean(self.buf)), "n_episodes": len(self.buf)})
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


def sim_config(cfg: dict, pf: float | None, learner_bkt: dict | None) -> dict:
    """Cấu hình bộ mô phỏng cho một kịch bản: prereq_learn_factor riêng (độ bền) và/hoặc tham số người học giả theo
    KC (ước lượng từ dữ liệu thật). Planner không đổi."""
    if pf is None and not learner_bkt:
        return cfg["sim"]
    s = dict(cfg["sim"])
    if pf is not None:
        s["prereq_learn_factor"] = pf
    if learner_bkt:
        s["learner_bkt"] = learner_bkt
    return s


def eval_task(seed: int, model_dir: str, quick: bool, policies=POLICIES_IMPROVE,
              learner_bkt: dict | None = None) -> list[dict]:
    from src.rl.env import load_model
    cfg = load_settings()
    crit = load_criteria()
    graph, bank = SkillGraph(), load_bank()
    _, test = split_learners(cfg)
    test = test[:QUICK["n_test"]] if quick else test
    sig = {"rmse200": cfg["scoring"]["eval"]["rmse_200w"], "sigma0.2": {c: cfg["sim"]["sigma_optimistic"] for c in crit}}
    model = load_model(str(Path(model_dir) / f"seed{seed}.zip")) if "ppo_v3" in policies else None
    rows = []
    for scen, (sname, pf) in SCENARIOS.items():
        c = dict(cfg, ppo_v3_model=model, sim=sim_config(cfg, pf, learner_bkt))   # chỉ bộ mô phỏng đổi
        for pol in policies:
            for r in simulate(pol, test, bank, graph, c, sig[sname], cfg["budget"]["steps"], seed, budget=True):
                r.pop("start_obs")
                rows.append({"scenario": scen, **r})
    return rows


def summarize(df):
    per_seed = (df.groupby(["scenario", "policy", "steps", "seed"])
                .agg(e_p_obs=("e_p_obs", "mean"), e_p_true=("e_p_true", "mean"), n_review=("n_review", "mean"))
                .reset_index())
    out = (per_seed.groupby(["scenario", "policy", "steps"])
           .agg(e_p_obs_mean=("e_p_obs", "mean"), e_p_obs_sd_seed=("e_p_obs", "std"),
                e_p_true_mean=("e_p_true", "mean"), e_p_true_sd_seed=("e_p_true", "std"),
                n_review_mean=("n_review", "mean")).reset_index())
    out["policy"] = pd.Categorical(out["policy"], [p for p in POLICIES_IMPROVE if p in set(df["policy"])])
    return out.sort_values(["scenario", "steps", "policy"]).round(4)


def ttests(df):
    rows = []
    for (scen, steps), g in df.groupby(["scenario", "steps"]):
        for metric in ("e_p_obs", "e_p_true"):
            wide = g.pivot_table(index=["seed", "learner"], columns="policy", values=metric)
            for main in [p for p in ("knowlp_g", "ppo_v3") if p in wide.columns]:
                for other in [p for p in POLICIES_IMPROVE if p in wide.columns]:
                    if other == main or (main == "ppo_v3" and other == "knowlp_g"):
                        continue
                    pair = wide[[main, other]].dropna()
                    t, p = stats.ttest_rel(pair[main], pair[other])
                    rows.append({"scenario": scen, "steps": steps, "metric": metric, "policy": main, "vs": other,
                                 "n": len(pair), "mean_diff": round((pair[main] - pair[other]).mean(), 4),
                                 "t": round(t, 3), "p": float(f"{p:.3g}")})
    return pd.DataFrame(rows)


def ci_by_learner(df, main: str = "knowlp_g", level: float = 0.95):
    """Chênh lệch E_p thật main − chính sách khác: lấy trung bình qua seed cho mỗi người học trước, rồi t-test ghép
    cặp một mẫu trên n người học (không coi các seed là quan sát độc lập)."""
    rows = []
    for (scen, steps), g in df.groupby(["scenario", "steps"]):
        wide = g.groupby(["learner", "policy"])["e_p_true"].mean().unstack()
        if main not in wide.columns:
            continue
        for other in [p for p in POLICIES_IMPROVE if p in wide.columns and p != main]:
            d = (wide[main] - wide[other]).dropna().to_numpy()
            n, mean = len(d), float(d.mean())
            se = float(d.std(ddof=1) / np.sqrt(n)) if n > 1 else float("nan")
            h = float(stats.t.ppf(0.5 + level / 2, n - 1) * se) if n > 1 else float("nan")
            p = float(stats.ttest_1samp(d, 0.0).pvalue) if n > 1 else float("nan")
            rows.append({"scenario": scen, "steps": steps, "policy": main, "vs": other, "n_learners": n,
                         "mean_diff": round(mean, 5), "ci_low": round(mean - h, 5), "ci_high": round(mean + h, 5),
                         "p": float(f"{p:.3g}")})
    return pd.DataFrame(rows)


def plot(summary, path):
    scens = list(SCENARIOS)
    fig, axes = plt.subplots(2, 2, figsize=(13, 9))
    titles = {"rmse200": "σ = RMSE 200 từ (chính)", "sigma0.2": "σ = 0,2 (lạc quan)",
              "robust_pf0.3": "Độ bền: mô phỏng prereq_learn_factor = 0,3", "robust_pf1.0":
              "Độ bền: mô phỏng prereq_learn_factor = 1,0 (tiên quyết không ảnh hưởng)"}
    for ax, scen in zip(axes.flat, scens):
        s = summary[summary["scenario"] == scen]
        for pol in [p for p in POLICIES_IMPROVE if p in set(s["policy"])]:
            d = s[s["policy"] == pol]
            c, mk, ls = STYLE[pol]
            ax.errorbar(d["steps"], d["e_p_true_mean"], yerr=d["e_p_true_sd_seed"], label=LABEL[pol],
                        color=c, marker=mk, linestyle=ls, capsize=3)
        ax.set_title("E_p thật — " + titles[scen], fontsize=10)
        ax.set_xlabel("Ngân sách N (số bài)")
        ax.set_xticks(sorted(s["steps"].unique()))
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    fig.suptitle("Cải tiến planner — tập kiểm tra người học giả, mọi chính sách làm đúng N bài", fontsize=11)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--eval-only", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--no-ppo", action="store_true", help="bỏ ppo_v3 (vd. mô hình cũ không khớp số KC sau MR3)")
    ap.add_argument("--out", help="thư mục ra (mặc định improve.out_dir)")
    ap.add_argument("--learner-bkt", choices=["hand", "estimated"], default="hand",
                    help="estimated: người học giả dùng learn/slip ước lượng từ SLAM (khối bkt_estimated) cho các KC "
                         "có trong đó; planner giữ tham số đặt tay")
    a = ap.parse_args()
    cfg = load_settings()
    imp = cfg["improve"]
    seeds = cfg["rl"]["train_seeds"][:QUICK["seeds"]] if a.quick else cfg["rl"]["train_seeds"]
    suffix = "_quick" if a.quick else ""
    model_dir = str(ROOT / (imp["ppo_v3"]["model_dir"] + suffix))
    out = Path(a.out) if a.out else ROOT / (imp["out_dir"] + suffix)
    policies = tuple(p for p in POLICIES_IMPROVE if not (a.no_ppo and p == "ppo_v3"))
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    if not a.eval_only and "ppo_v3" in policies:
        ts = QUICK["timesteps"] if a.quick else imp["ppo_v3"]["total_timesteps"]
        with ProcessPoolExecutor(max_workers=min(a.jobs, len(seeds))) as ex:
            futs = [ex.submit(train_one, s, ts, model_dir) for s in seeds]
            curve = pd.DataFrame([r for f in futs for r in f.result()])
        curve.to_csv(out / "learning_curve.csv", index=False)
        m = curve.groupby("timesteps")["mean_e_p_obs"].mean()
        k = max(1, len(m) // 10)
        print(f"Huấn luyện: {time.time() - t0:.0f} s. E_p quan sát trung bình mỗi tập (seed gộp): "
              f"10% đầu {m.iloc[:k].mean():.4f}, 10% cuối {m.iloc[-k:].mean():.4f}")
        fig, ax = plt.subplots(figsize=(7, 4))
        for s, d in curve.groupby("seed"):
            ax.plot(d["timesteps"], d["mean_e_p_obs"], alpha=0.6, label=f"seed {s}")
        ax.set_xlabel("số bước huấn luyện")
        ax.set_ylabel("E_p quan sát trung bình mỗi tập (độ dài 10–40)")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
        fig.tight_layout()
        fig.savefig(out / "learning_curve.png", dpi=130)
        plt.close(fig)

    with ProcessPoolExecutor(max_workers=a.jobs) as ex:
        lb = learner_bkt_from(cfg.get("bkt_estimated")) if a.learner_bkt == "estimated" else None
        if a.learner_bkt == "estimated" and not lb:
            raise SystemExit("Chưa có khối bkt_estimated trong config/settings.yaml (chạy scripts/fit_bkt_slam.py).")
        futs = [ex.submit(eval_task, s, model_dir, a.quick, policies, lb) for s in seeds]
        df = pd.DataFrame([r for f in futs for r in f.result()])
    assert (df["n_done"] == df["steps"]).all(), "có dòng số bài khác N"
    df.to_csv(out / "results.csv", index=False)
    summary = summarize(df)
    summary.to_csv(out / "summary.csv", index=False)
    tt = ttests(df)
    tt.to_csv(out / "ttest.csv", index=False)
    ci = ci_by_learner(df)
    ci.to_csv(out / "ci_learner.csv", index=False)
    plot(summary, out / "ep_by_budget.png")
    digest = hashlib.sha256((out / "results.csv").read_bytes()).hexdigest()[:16]
    pd.set_option("display.width", 200)
    print(f"\n{len(df)} dòng, {time.time() - t0:.0f} s. SHA-256(results.csv) = {digest}")
    for scen in SCENARIOS:
        s = summary[summary["scenario"] == scen]
        print(f"\n== {scen}: E_p thật ==")
        print(s.pivot(index="policy", columns="steps", values="e_p_true_mean").to_string())
        c = ci[(ci["scenario"] == scen) & (ci["vs"] == "greedy_nograph")]
        if len(c):
            print("KnowLP-G − tham lam không đồ thị (KTC 95% theo người học):")
            print(c[["steps", "n_learners", "mean_diff", "ci_low", "ci_high", "p"]].to_string(index=False))
    print(f"\nĐã ghi vào {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
