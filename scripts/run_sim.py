"""Toàn bộ thí nghiệm mô phỏng ngày 9 trong MỘT lệnh, seed cố định:

    python scripts/run_sim.py            # 4 chính sách × 500 người học × 5 seed × mốc 5/10/15/20 × 2 kịch bản σ
    python scripts/run_sim.py --quick    # chạy nhỏ để thử (50 người học, 2 seed)
    python scripts/run_sim.py --steps 5 10 20 40 60 80 --out data/processed/sim_long   # độ nhạy theo độ dài

Người học: điểm 6 tiêu chí lấy mẫu từ ELLIPSE (mỗi seed một mẫu khác). Kho bài: bảng exercise của DB
(chỉ đọc id, KC, độ khó, dạng bài). Kịch bản σ: "rmse200" = scoring.eval.rmse_200w từng tiêu chí (chính);
"sigma0.2" = sim.sigma_optimistic (lạc quan). Ghi vào data/processed/sim/ (hoặc --out):
    results.csv  summary.csv  ttest.csv  sanity.csv  ep_by_steps.png
"""
import argparse
import hashlib
import sys
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import db_path, load_criteria, load_settings  # noqa: E402
from src.db import connect  # noqa: E402
from src.kc.graph import SkillGraph  # noqa: E402
from src.planner.path import ExerciseBank  # noqa: E402
from src.sim.runner import POLICIES, simulate  # noqa: E402

ELLIPSE = ROOT / "data" / "raw" / "ellipse" / "ELLIPSE_Final_github_train.csv"
LABEL = {"random": "Ngẫu nhiên", "fixed": "Thứ tự cố định", "knowlp_no_s": "KnowLP bỏ S-Agent",
         "knowlp": "KnowLP đầy đủ"}
SCEN_LABEL = {"rmse200": "σ = RMSE bản 200 từ (chính)", "sigma0.2": "σ = 0,2 (lạc quan)"}


def learners(n: int, seed: int) -> list[dict]:
    crit = load_criteria()
    df = pd.read_csv(ELLIPSE).sample(n, random_state=seed)
    return [{c: float(r[c.capitalize()]) for c in crit} for _, r in df.iterrows()]


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    per_seed = (df.groupby(["scenario", "policy", "steps", "seed"])
                .agg(e_p_obs=("e_p_obs", "mean"), e_p_true=("e_p_true", "mean"), n_done=("n_done", "mean"),
                     n_s=("n_s", "mean")).reset_index())
    out = (per_seed.groupby(["scenario", "policy", "steps"])
           .agg(e_p_obs_mean=("e_p_obs", "mean"), e_p_obs_sd_seed=("e_p_obs", "std"),
                e_p_true_mean=("e_p_true", "mean"), e_p_true_sd_seed=("e_p_true", "std"),
                n_done_mean=("n_done", "mean"), n_s_mean=("n_s", "mean")).reset_index())
    out["policy"] = pd.Categorical(out["policy"], POLICIES)
    return out.sort_values(["scenario", "steps", "policy"]).round(4)


def ttests(df: pd.DataFrame) -> pd.DataFrame:
    """t-test ghép cặp theo (seed, người học): KnowLP đầy đủ so với từng chính sách khác."""
    rows = []
    for (scen, steps), g in df.groupby(["scenario", "steps"]):
        wide_o = g.pivot_table(index=["seed", "learner"], columns="policy", values="e_p_obs")
        wide_t = g.pivot_table(index=["seed", "learner"], columns="policy", values="e_p_true")
        for other in POLICIES[:-1]:
            for metric, wide in (("e_p_obs", wide_o), ("e_p_true", wide_t)):
                pair = wide[["knowlp", other]].dropna()
                diff = pair["knowlp"] - pair[other]
                t, p = stats.ttest_rel(pair["knowlp"], pair[other])
                rows.append({"scenario": scen, "steps": steps, "metric": metric, "vs": other, "n": len(pair),
                             "mean_diff": round(diff.mean(), 4), "t": round(t, 3), "p": float(f"{p:.3g}")})
    return pd.DataFrame(rows)


def plot(summary: pd.DataFrame, path: Path) -> None:
    scens = list(SCEN_LABEL)
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5), sharey=False)
    panels = [(scens[0], "e_p_obs", "E_p quan sát — " + SCEN_LABEL[scens[0]]),
              (scens[1], "e_p_obs", "E_p quan sát — " + SCEN_LABEL[scens[1]]),
              (scens[0], "e_p_true", "E_p thật (mastery ẩn, không nhiễu)")]
    styles = {"random": ("#9e9e9e", "o", ":"), "fixed": ("#f0a030", "s", "--"),
              "knowlp_no_s": ("#5b8def", "^", "-."), "knowlp": ("#d9534f", "D", "-")}
    for ax, (scen, metric, title) in zip(axes, panels):
        s = summary[summary["scenario"] == scen]
        for pol in POLICIES:
            d = s[s["policy"] == pol]
            c, mk, ls = styles[pol]
            ax.errorbar(d["steps"], d[f"{metric}_mean"], yerr=d[f"{metric}_sd_seed"], label=LABEL[pol],
                        color=c, marker=mk, linestyle=ls, capsize=3)
        ax.set_title(title, fontsize=10)
        ax.set_xlabel("Số bước (bài tập)")
        ax.set_xticks(sorted(s["steps"].unique()))
        ax.axhline(0, color="black", lw=0.6)
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("E_p trung bình (thanh lỗi: độ lệch chuẩn theo seed)")
    axes[0].legend(fontsize=9)
    fig.suptitle("E_p theo số bước — mô phỏng 500 người học × 5 seed (mô phỏng dùng cùng đồ thị với KnowLP)",
                 fontsize=11)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "data" / "processed" / "sim"))
    ap.add_argument("--steps", type=int, nargs="+",
                    help="mốc số bước, thay sim.steps (phân tích độ nhạy; nên ghi ra --out riêng)")
    a = ap.parse_args()

    cfg = load_settings()
    sc = cfg["sim"]
    n, seeds = (50, sc["seeds"][:2]) if a.quick else (sc["n_learners"], sc["seeds"])
    steps = sorted(a.steps) if a.steps else sc["steps"]
    crit = load_criteria()
    sigmas = {"rmse200": cfg["scoring"]["eval"]["rmse_200w"], "sigma0.2": {c: sc["sigma_optimistic"] for c in crit}}
    graph = SkillGraph()
    con = connect(db_path())
    bank = ExerciseBank.from_db(con)
    con.close()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    rows = []
    for seed in seeds:
        pool = learners(n, seed)
        for scen, sigma in sigmas.items():
            for pol in POLICIES:
                for r in simulate(pol, pool, bank, graph, cfg, sigma, steps, seed):
                    r.pop("start_obs")
                    rows.append({"scenario": scen, **r})
        print(f"  seed {seed}: xong ({time.time() - t0:.0f} s)")
    df = pd.DataFrame(rows)
    df.to_csv(out / "results.csv", index=False)
    summary = summarize(df)
    summary.to_csv(out / "summary.csv", index=False)
    tt = ttests(df)
    tt.to_csv(out / "ttest.csv", index=False)
    plot(summary, out / "ep_by_steps.png")

    # Kiểm tra hợp lý: người học đã vững mọi KC (điểm 4,9) -> E_p gần 0. Chỉ xét θ (min_correct = 0): với điều kiện
    # số câu đúng, điểm bài viết cao chưa đủ để vững nên người học này vẫn phải làm bài.
    mastered = [{c: 4.9 for c in crit}] * 100
    cfg_theta = dict(cfg, mastery=dict(cfg["mastery"], min_correct=0))
    san = []
    for pol in POLICIES:
        for r in simulate(pol, mastered, bank, graph, cfg_theta, sigmas["rmse200"], [10], 0):
            san.append({"policy": pol, "e_p_obs": r["e_p_obs"], "e_p_true": r["e_p_true"], "n_done": r["n_done"]})
    sanity = pd.DataFrame(san).groupby("policy").mean().reindex(POLICIES).round(4)
    sanity.to_csv(out / "sanity.csv")

    digest = hashlib.sha256((out / "results.csv").read_bytes()).hexdigest()[:16]
    pd.set_option("display.width", 160)
    print(f"\n{len(df)} dòng, {time.time() - t0:.0f} s. SHA-256(results.csv) = {digest}")
    print("\nE_p trung bình (độ lệch chuẩn theo seed):")
    show = summary.copy()
    show["policy"] = show["policy"].map(LABEL)
    print(show[["scenario", "steps", "policy", "e_p_obs_mean", "e_p_obs_sd_seed", "e_p_true_mean",
                "e_p_true_sd_seed", "n_done_mean", "n_s_mean"]].to_string(index=False))
    print("\nt-test ghép cặp KnowLP đầy đủ − chính sách khác:")
    print(tt.to_string(index=False))
    print("\nKiểm tra hợp lý — người học đã vững (điểm 4,9), 10 bước:")
    print(sanity.to_string())
    print(f"\nĐã ghi vào {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
