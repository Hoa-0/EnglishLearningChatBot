"""Gán bài trong kho chung (9 KC ngữ pháp) vào điểm ngữ pháp bằng luật → bảng exercise_point; lấy mẫu kiểm tay.

    python scripts/classify_grammar_points.py [--db data/demo.db]          # phân loại lại toàn kho, in độ phủ
    python scripts/classify_grammar_points.py --sample 100 [--seed 7]      # -> .local/grammar_point_check/sample.csv
    python scripts/classify_grammar_points.py --summarize                  # độ chính xác sau khi chấm cột valid

Độ phủ = tỉ lệ bài có điểm cụ thể (không rơi vào "<kc>_other"); mục tiêu ≥ 80%. Độ chính xác kiểm tay: mục tiêu ≥ 90%.
Bài lấy từ dữ liệu Cambridge: file mẫu để ở .local/ (không đưa lên git).
"""
import argparse
import csv
import json
import random
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import config  # noqa: E402
from src.db import connect, create_schema  # noqa: E402
from src.grammar import points as gp  # noqa: E402

OUT = ROOT / ".local" / "grammar_point_check" / "sample.csv"
FIELDS = ["exercise_id", "kc", "point", "name_vi", "wrong", "right", "valid", "note"]
_NEEDS_NLP = {"K3", "K8"}


def _rows(con: sqlite3.Connection) -> list[dict]:
    kcs = gp.grammar_kcs()
    owned = "owner_user_id" in {r[1] for r in con.execute("PRAGMA table_info(exercise)")}
    where = "AND owner_user_id IS NULL " if owned else ""
    out = []
    for r in con.execute(f"SELECT id, kc, type, prompt, options, answer, source FROM exercise "
                         f"WHERE kc IN ({','.join('?' * len(kcs))}) {where}ORDER BY id", kcs):
        out.append({"id": r[0], "kc": r[1], "type": r[2], "prompt": r[3],
                    "options": json.loads(r[4]) if r[4] else None, "answer": json.loads(r[5]),
                    "source": json.loads(r[6] or "{}")})
    return out


def classify_all(con: sqlite3.Connection, nlp=None, batch: int = 500) -> dict[str, tuple[int, int]]:
    rows = _rows(con)
    texts = []
    for ex in rows:
        if ex["kc"] in _NEEDS_NLP and gp.wrong_sentence(ex):
            right = gp._text(ex["answer"])
            if isinstance(right, str):
                texts.append(" ".join(right.split()))
    if texts:
        if nlp is not None:
            gp._NLP = nlp
        gp.warm(texts, batch)
    out = [(ex["id"], ex["kc"], gp.classify(ex)) for ex in rows]
    with con:
        con.execute("DELETE FROM exercise_point")
        con.executemany("INSERT INTO exercise_point(exercise_id, kc, point) VALUES (?,?,?)", out)
    cov: dict[str, list[int]] = {kc: [0, 0] for kc in gp.grammar_kcs()}
    for _, kc, p in out:
        cov[kc][1] += 1
        cov[kc][0] += not p.endswith("_other")
    return {k: (a, b) for k, (a, b) in cov.items()}


def sample(con: sqlite3.Connection, n: int, seed: int) -> list[dict]:
    """Ngẫu nhiên đều trên mọi bài có điểm cụ thể (theo tỉ lệ kho), để độ chính xác đại diện cho toàn kho."""
    names = {p["id"]: p["name_vi"] for p in gp.load_points()["points"]}
    pool = con.execute("SELECT point, exercise_id FROM exercise_point WHERE point NOT LIKE '%\\_other' ESCAPE '\\' "
                       "ORDER BY exercise_id").fetchall()
    picked = sorted(random.Random(seed).sample(pool, min(n, len(pool))), key=lambda x: (x[0], x[1]))
    rows = []
    for p, eid in picked:
        r = con.execute("SELECT kc, type, prompt, options, answer FROM exercise WHERE id = ?", (eid,)).fetchone()
        ex = {"kc": r[0], "type": r[1], "prompt": r[2], "options": json.loads(r[3]) if r[3] else None,
              "answer": json.loads(r[4])}
        rows.append({"exercise_id": eid, "kc": r[0], "point": p, "name_vi": names.get(p, p),
                     "wrong": gp.wrong_sentence(ex) or r[2], "right": gp._text(ex["answer"]), "valid": "", "note": ""})
    return rows


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})


def summarize(path: Path) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r["valid"].strip() in ("0", "1")]
    by: dict[str, dict] = defaultdict(lambda: {"n": 0, "valid": 0})
    for r in rows:
        by[r["point"]]["n"] += 1
        by[r["point"]]["valid"] += int(r["valid"])
    valid = sum(int(r["valid"]) for r in rows)
    return {"n": len(rows), "valid": valid, "rate": valid / len(rows) if rows else 0.0, "by_point": dict(by)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", help="DB (mặc định DB của ứng dụng)")
    ap.add_argument("--sample", type=int, help="chỉ lấy mẫu kiểm tay (không phân loại lại)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--summarize", action="store_true")
    a = ap.parse_args(argv)
    if a.summarize:
        s = summarize(Path(a.out))
        print(f"Đã chấm {s['n']} bài, đúng điểm {s['valid']} ({s['rate']:.0%}); mục tiêu ≥ 90%.")
        for p, v in sorted(s["by_point"].items()):
            print(f"  {p:24} {v['valid']}/{v['n']}")
        return 0
    db = Path(a.db) if a.db else config.db_path()
    if not db.exists():
        print(f"Không thấy DB {db}.")
        return 1
    con = connect(db)
    create_schema(con)
    if a.sample:
        rows = sample(con, a.sample, a.seed)
        if not rows:
            print("Chưa có nhãn điểm: chạy lệnh này không kèm --sample trước.")
            return 1
        write_csv(rows, Path(a.out))
        print(f"Ghi {len(rows)} bài vào {a.out}. Điền cột valid (1 = đúng điểm, 0 = sai), rồi chạy --summarize.")
        return 0
    cov = classify_all(con)
    tot_a, tot_b = sum(x for x, _ in cov.values()), sum(y for _, y in cov.values())
    print(f"DB {db}: {tot_b} bài thuộc 9 KC ngữ pháp, {tot_a} có điểm cụ thể ({tot_a / max(tot_b, 1):.0%}).")
    for kc, (x, y) in cov.items():
        print(f"  {kc:4} {x:6}/{y:<6} ({x / max(y, 1):.0%})")
    counts = con.execute("SELECT point, COUNT(*) FROM exercise_point GROUP BY point ORDER BY point").fetchall()
    print("  " + ", ".join(f"{p} {n}" for p, n in counts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
