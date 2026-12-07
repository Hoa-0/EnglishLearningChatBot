"""MR5 · Mô phỏng ngân sách cố định trong MỘT lệnh, seed cố định (thiết kế: khối `budget` trong config/settings.yaml):

    python scripts/run_sim_budget.py            # đầy đủ
    python scripts/run_sim_budget.py --quick    # chạy nhỏ để thử (50 người học, 2 seed) -> data/processed/sim_budget_quick

Mọi chính sách làm ĐÚNG N bài (budget.steps); khi chính sách không còn gì để làm (mọi KC mục tiêu ước lượng >= θ)
thì dùng quy tắc ôn chung `review_step` (src/sim/runner.py), giống nhau cho mọi chính sách.
    A. 4 chính sách ngày 9, người học như ngày 9 (sim.n_learners mẫu ELLIPSE mỗi seed).
    B. 5 chính sách (thêm ppo) trên tập kiểm tra của MR2; seed mô phỏng n dùng models/ppo/seed{n}.zip.
       PPO chỉ huấn luyện tới path_length (10) bước: N > 10 là ngoài phân phối huấn luyện.
Đây là thay đổi thiết kế đặt ra SAU khi thấy kết quả ngày 9 — không thay kết luận chính của ngày 9.
Ghi vào data/processed/sim_budget/:
    results_A.csv  results_B.csv  summary.csv  ttest.csv  sanity.csv  ep_by_budget.png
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
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.run_sim import learners  # noqa: E402
from scripts.train_ppo import load_bank, split_learners  # noqa: E402
from src.config import load_criteria, load_settings  # noqa: E402
from src.kc.graph import SkillGraph  # noqa: E402
from src.sim.runner import POLICIES, POLICIES_RL, simulate  # noqa: E402

LABEL = {"random": "Ngẫu nhiên", "fixed": "Thứ tự cố định", "knowlp_no_s": "KnowLP bỏ S-Agent",
         "knowlp": "KnowLP đầy đủ", "ppo": "PPO (P-Agent học)"}
PART = {"A": ("knowlp", POLICIES), "B": ("ppo", POLICIES_RL)}     # phần -> (chính sách so sánh chính, các chính sách)
STYLE = {"random": ("#9e9e9e", "o", ":"), "fixed": ("#f0a030", "s", "--"), "knowlp_no_s": ("#5b8def", "^", "-."),
         "knowlp": ("#d9534f", "D", "-"), "ppo": ("#2e9e5b", "v", "-")}


def sigmas(cfg):
    return {"rmse200": cfg["scoring"]["eval"]["rmse_200w"],
            "sigma0.2": {c: cfg["sim"]["sigma_optimistic"] for c in load_criteria()}}


def run_task(part: str, seed: int, quick: bool) -> list[dict]:
    """Một (phần, seed): mọi chính sách của phần × 2 kịch bản σ. Chạy trong tiến trình riêng."""
    cfg = load_settings()
    graph, bank = SkillGraph(), load_bank()
    steps = cfg["budget"]["steps"]
    n = 50 if quick else cfg["sim"]["n_learners"]
    if part == "A":
        pool = learners(n, seed)
    else:
        from src.rl.env import load_model
        _, pool = split_learners(cfg)
        pool = pool[:n] if quick else pool
        cfg = dict(cfg, rl=dict(cfg["rl"], model=load_model(str(ROOT / cfg["rl"].get("model_dir", "models/ppo") / f"seed{seed}.zip"))))
    rows = []
    for scen, sigma in sigmas(cfg).items():
        for pol in PART[part][1]:
            for r in simulate(pol, pool, bank, graph, cfg, sigma, steps, seed, budget=True):
                r.pop("start_obs")
                rows.append({"part": part, "scenario": scen, **r})
    return rows


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    per_seed = (df.groupby(["part", "scenario", "policy", "steps", "seed"])
                .agg(e_p_obs=("e_p_obs", "mean"), e_p_true=("e_p_true", "mean"), n_done=("n_done", "mean"),
                     n_review=("n_review", "mean"), n_s=("n_s", "mean")).reset_index())
    out = (per_seed.groupby(["part", "scenario", "policy", "steps"])
           .agg(e_p_obs_mean=("e_p_obs", "mean"), e_p_obs_sd_seed=("e_p_obs", "std"),
                e_p_true_mean=("e_p_true", "mean"), e_p_true_sd_seed=("e_p_true", "std"),
                n_done_mean=("n_done", "mean"), n_review_mean=("n_review", "mean"),
                n_s_mean=("n_s", "mean")).reset_index())
    out["policy"] = pd.Categorical(out["policy"], POLICIES_RL)
    return out.sort_values(["part", "scenario", "steps", "policy"]).round(4)


def ttests(df: pd.DataFrame) -> pd.DataFrame:
    """t-test ghép cặp theo (seed, người học): chính sách chính của phần − từng chính sách khác."""
    rows = []
    for (part, scen, steps), g in df.groupby(["part", "scenario", "steps"]):
        main, pols = PART[part]
        for metric in ("e_p_obs", "e_p_true"):
            wide = g.pivot_table(index=["seed", "learner"], columns="policy", values=metric)
            for other in pols:
                if other == main:
                    continue
                pair = wide[[main, other]].dropna()
                t, p = stats.ttest_rel(pair[main], pair[other])
                rows.append({"part": part, "scenario": scen, "steps": steps, "metric": metric,
                             "policy": main, "vs": other, "n": len(pair),
                             "mean_diff": round((pair[main] - pair[other]).mean(), 4), "t": round(t, 3),
                             "p": float(f"{p:.3g}")})
    return pd.DataFrame(rows)


def plot(summary: pd.DataFrame, path: Path) -> None:
    have = set(summary["part"])
    panels = [("A", "e_p_true", "A · E_p thật — người học như ngày 9"),
              ("A", "e_p_obs", "A · E_p quan sát (σ = RMSE 200 từ)"),
              ("B", "e_p_true", "B · E_p thật — tập kiểm tra MR2 (PPO > 10 bài: ngoài phân phối)"),
              ("B", "e_p_obs", "B · E_p quan sát (σ = RMSE 200 từ)")]
    panels = [p for p in panels if p[0] in have]
    fig, axes = plt.subplots(len(panels) // 2, 2, figsize=(13, 4.5 * (len(panels) // 2)), squeeze=False)
    for ax, (part, metric, title) in zip(axes.flat, panels):
        s = summary[(summary["part"] == part) & (summary["scenario"] == "rmse200")]
        for pol in PART[part][1]:
            d = s[s["policy"] == pol]
            c, mk, ls = STYLE[pol]
            ax.errorbar(d["steps"], d[f"{metric}_mean"], yerr=d[f"{metric}_sd_seed"], label=LABEL[pol],
                        color=c, marker=mk, linestyle=ls, capsize=3)
        ax.set_title(title, fontsize=10)
        ax.set_xlabel("Ngân sách N (số bài, mọi chính sách làm đúng N)")
        ax.set_xticks(sorted(s["steps"].unique()))
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    for row in axes:
        row[0].set_ylabel("E_p trung bình (thanh lỗi: độ lệch chuẩn theo seed)")
    fig.suptitle("MR5 · E_p theo ngân sách cố định — quy tắc ôn chung sau khi đạt θ "
                 "(mô phỏng dùng cùng đồ thị với KnowLP)", fontsize=11)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--jobs", type=int, default=4, help="số tiến trình song song (không đổi kết quả)")
    ap.add_argument("--parts", nargs="+", default=list(PART), choices=list(PART), help="chỉ chạy một số phần")
    ap.add_argument("--out", help="thư mục ra (mặc định data/processed/sim_budget[_quick])")
    a = ap.parse_args()
    cfg = load_settings()
    seeds = cfg["sim"]["seeds"][:2] if a.quick else cfg["sim"]["seeds"]
    out = Path(a.out) if a.out else ROOT / "data" / "processed" / ("sim_budget_quick" if a.quick else "sim_budget")
    out.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    parts = [p for p in PART if p in a.parts]
    tasks = [(p, s) for p in parts for s in seeds]
    with ProcessPoolExecutor(max_workers=a.jobs) as ex:
        futs = {t: ex.submit(run_task, *t, a.quick) for t in tasks}
        res = {}
        for t, f in futs.items():
            res[t] = f.result()
            print(f"  phần {t[0]} seed {t[1]}: xong ({time.time() - t0:.0f} s)")
    df = pd.DataFrame([r for t in tasks for r in res[t]])       # thứ tự cố định, không phụ thuộc thứ tự xong
    bad = df[df["n_done"] != df["steps"]]
    assert bad.empty, f"{len(bad)} dòng có số bài khác N"
    for part in parts:
        df[df["part"] == part].to_csv(out / f"results_{part}.csv", index=False)
    summary = summarize(df)
    summary.to_csv(out / "summary.csv", index=False)
    tt = ttests(df)
    tt.to_csv(out / "ttest.csv", index=False)
    plot(summary, out / "ep_by_budget.png")

    # Kiểm tra hợp lý: người học đã vững mọi KC (điểm 4,9) -> E_p gần 0 dù làm đủ N bài
    graph, bank = SkillGraph(), load_bank()
    mastered = [{c: 4.9 for c in load_criteria()}] * 100
    san = []
    for pol in POLICIES:
        for r in simulate(pol, mastered, bank, graph, cfg, sigmas(cfg)["rmse200"], [10], 0, budget=True):
            san.append({"policy": pol, "e_p_obs": r["e_p_obs"], "e_p_true": r["e_p_true"], "n_done": r["n_done"],
                        "n_review": r["n_review"]})
    sanity = pd.DataFrame(san).groupby("policy").mean().reindex(POLICIES).round(4)
    sanity.to_csv(out / "sanity.csv")

    digests = {p: hashlib.sha256((out / f"results_{p}.csv").read_bytes()).hexdigest()[:16] for p in parts}
    pd.set_option("display.width", 180)
    print(f"\n{len(df)} dòng, {time.time() - t0:.0f} s. Mọi dòng n_done = N. SHA-256: {digests}")
    show = summary.copy()
    show["policy"] = show["policy"].map(LABEL)
    print("\nE_p trung bình (độ lệch chuẩn theo seed):")
    print(show.to_string(index=False))
    print("\nt-test ghép cặp (A: KnowLP đầy đủ − khác; B: PPO − khác):")
    print(tt.to_string(index=False))
    print("\nKiểm tra hợp lý — người học đã vững (điểm 4,9), N = 10:")
    print(sanity.to_string())
    print(f"\nĐã ghi vào {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
