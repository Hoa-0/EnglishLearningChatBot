"""Dữ liệu làm bài thật SLAM 2018 (Duolingo, track en_es: người nói tiếng Tây Ban Nha học tiếng Anh; CC BY-NC 4.0)
để ước lượng tham số BKT theo KC (thay cho thử nghiệm với người học thật, vì không có người học).

Mỗi dòng token là một từ của câu ĐÁP ÁN tiếng Anh; nhãn 1 = người học sai ở từ đó. Map sang KC theo từ loại Penn
(trong fPOS của cột đặc điểm hình thái) — chỉ các KC nhận ra được từ từ loại:
    K5 mạo từ (a/an/the) · K8 giới từ (ADP) · K4 động từ hiện tại chia theo chủ ngữ (VBZ, VBP)
    K3 dạng quá khứ (VBD, VBN) · K13 danh từ số nhiều (NNS)
Các KC khác (chính tả, dấu câu, chọn từ, câu, từ nối, bố cục, …) không đo được từ dữ liệu này.
"""
import random
import re
from pathlib import Path

ARTICLES = {"a", "an", "the"}
KC_BY_FPOS = {"VBZ": "K4", "VBP": "K4", "VBD": "K3", "VBN": "K3", "NNS": "K13"}
_META = re.compile(r"(\w+):(\S+)")


def parse(path: Path):
    """Từng token: {user, days, format, token, pos, fpos, label}. Dòng trống ngăn bài; dòng '# prompt' bỏ qua."""
    meta = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line.strip():
                continue
            if line.startswith("# user:"):
                kv = dict(_META.findall(line[2:]))
                meta = {"user": kv["user"], "days": float(kv["days"]), "format": kv.get("format")}
                continue
            if line.startswith("#"):
                continue
            cols = line.split()
            if len(cols) < 7 or not meta:
                continue
            fpos = next((x.split("++", 1)[1] for x in cols[3].split("|") if x.startswith("fPOS=") and "++" in x), "")
            yield {**meta, "token": cols[1], "pos": cols[2], "fpos": fpos, "label": int(cols[-1])}


def kc_of(token: str, pos: str, fpos: str) -> str | None:
    if pos == "DET":
        return "K5" if token.lower() in ARTICLES else None
    if pos == "ADP":
        return "K8"
    return KC_BY_FPOS.get(fpos)


def sequences(rows):
    """Bảng cho pyBKT: user_id, skill_name, correct (1 = đúng), order_id (theo days, rồi thứ tự trong file)."""
    import pandas as pd
    out = []
    for i, r in enumerate(rows):
        kc = kc_of(r["token"], r["pos"], r["fpos"])
        if kc is not None:
            out.append((r["user"], kc, 1 - r["label"], r["days"], i))
    df = pd.DataFrame(out, columns=["user_id", "skill_name", "correct", "days", "pos"])
    df = df.sort_values(["user_id", "days", "pos"], kind="stable").reset_index(drop=True)
    df["order_id"] = range(len(df))
    return df[["user_id", "skill_name", "correct", "order_id"]]


def forward(obs: list[int], p: dict) -> list[float]:
    """Dự đoán P(đúng) TRƯỚC mỗi lần làm theo BKT chuẩn (không quên), rồi cập nhật bằng kết quả thật."""
    m, out = p["prior"], []
    for o in obs:
        pc = m * (1 - p["slip"]) + (1 - m) * p["guess"]
        out.append(pc)
        post = m * (1 - p["slip"]) / pc if o else m * p["slip"] / (1 - pc)
        m = post + (1 - post) * p["learn"]
    return out


def auc(y: list[int], s: list[float]) -> float | None:
    """AUC (Mann–Whitney, hạng trung bình cho giá trị bằng nhau); None nếu chỉ có một lớp."""
    pos = sum(y)
    neg = len(y) - pos
    if pos == 0 or neg == 0:
        return None
    order = sorted(range(len(s)), key=lambda i: s[i])
    ranks = [0.0] * len(s)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and s[order[j + 1]] == s[order[i]]:
            j += 1
        r = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = r
        i = j + 1
    rp = sum(r for r, t in zip(ranks, y) if t)
    return (rp - pos * (pos + 1) / 2) / (pos * neg)


def split_users(users, test_fraction: float, seed: int) -> tuple[list[str], list[str]]:
    us = sorted(set(users))
    random.Random(seed).shuffle(us)
    k = round(len(us) * test_fraction)
    return sorted(us[k:]), sorted(us[:k])


# --- ước lượng cực đại hợp lý (thay pyBKT: bản cài không có phần C++, quá chậm và tràn số với chuỗi dài) ---------
PARAMS = ("prior", "learn", "guess", "slip")
BOUNDS = {"prior": (0.001, 0.999), "learn": (0.0005, 0.5), "guess": (0.001, 0.499), "slip": (0.001, 0.499)}


def _pack(seqs: list[list[int]]):
    """Ma trận (người × bước) xếp theo độ dài giảm dần; ở bước t chỉ n_t người đầu còn lượt (tiền tố)."""
    import numpy as np
    seqs = sorted((s for s in seqs if s), key=len, reverse=True)
    T = len(seqs[0]) if seqs else 0
    obs = np.zeros((len(seqs), T), dtype=np.int8)
    for i, s in enumerate(seqs):
        obs[i, :len(s)] = s
    lens = np.array([len(s) for s in seqs])
    active = [int((lens > t).sum()) for t in range(T)]
    return obs, active


def _ll_packed(obs, active, p: dict) -> float:
    """Log-hợp lý của BKT chuẩn theo chiều tiến (chuẩn hoá từng bước nên không tràn số với chuỗi dài)."""
    import numpy as np
    m = np.full(obs.shape[0], p["prior"])
    total = 0.0
    for t, n in enumerate(active):
        o, mm = obs[:n, t], m[:n]
        pc = mm * (1 - p["slip"]) + (1 - mm) * p["guess"]
        po = np.where(o == 1, pc, 1 - pc)
        total += float(np.log(np.clip(po, 1e-12, 1)).sum())
        post = np.where(o == 1, mm * (1 - p["slip"]) / pc, mm * p["slip"] / (1 - pc))
        m[:n] = post + (1 - post) * p["learn"]
    return total


def log_likelihood(seqs: list[list[int]], p: dict) -> float:
    obs, active = _pack(seqs)
    return _ll_packed(obs, active, p)


def fit_kc(seqs: list[list[int]], seed: int = 0, starts: int = 4) -> dict:
    """Ước lượng prior, learn, guess, slip (guess, slip < 0,5 để tránh nghiệm suy biến) bằng Nelder–Mead trên không
    gian biến đổi sigmoid (luôn trong giới hạn; không cần gradient — gradient sai phân trên tổng hàng trăm nghìn số
    hạng làm L-BFGS-B dừng sớm), từ vài điểm khởi đầu; trả bộ có log-hợp lý cao nhất kèm 'log_likelihood'."""
    import numpy as np
    from scipy.optimize import minimize
    obs, active = _pack(seqs)
    lo = np.array([BOUNDS[k][0] for k in PARAMS])
    hi = np.array([BOUNDS[k][1] for k in PARAMS])

    def to_x(z):
        return lo + (hi - lo) / (1 + np.exp(-np.asarray(z)))

    def to_z(x):
        x = np.asarray(x, dtype=float)
        return np.log((x - lo) / (hi - x))

    rng = np.random.default_rng(seed)
    best = None
    for i in range(starts):
        x0 = [0.4, 0.1, 0.2, 0.1] if i == 0 else [rng.uniform(a, b) for a, b in
                                                   ((0.1, 0.9), (0.01, 0.3), (0.05, 0.4), (0.02, 0.3))]
        r = minimize(lambda z: -_ll_packed(obs, active, dict(zip(PARAMS, to_x(z)))), to_z(x0), method="Nelder-Mead",
                     options={"xatol": 1e-4, "fatol": 1e-3, "maxiter": 3000})
        if best is None or r.fun < best.fun:
            best = r
    return {**{k: float(v) for k, v in zip(PARAMS, to_x(best.x))}, "log_likelihood": float(-best.fun)}
