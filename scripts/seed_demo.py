"""Tạo hồ sơ mẫu cho demo bằng cách chạy HỆ THỐNG THẬT với một người học giả lập (không ghi tay dữ liệu).

    copy data\\app.db data\\demo.db
    python scripts/seed_demo.py --db data/demo.db [--stages 3] [--seed 0] [--serve]

- Bài viết: bài ELLIPSE thật (chỉ đọc), 150–250 từ, chọn trước theo seed, KHÔNG lọc theo điểm. Bài kiểm tra mỗi
  chặng: bài khác cùng mức điểm tổng (Overall) với bài đầu — ELLIPSE không có mã người viết —, mỗi bài một đề.
- Chấm bằng DeBERTa thật (hoặc máy phục vụ với --serve, kèm chẩn đoán Qwen theo KC).
- Câu trả lời: SimLearner (bộ mô phỏng ngày 9) khởi tạo từ điểm bài đầu; đúng/sai theo xác suất của nó, câu trả lời
  cụ thể từ src/bank/answers.py. Lộ trình, BKT, bài kiểm tra đi qua journey/PathSession như người dùng thật.
- Từ vựng (nếu kho có câu ví dụ): hai nhóm A2 đầu — học thẻ và làm một lượt mỗi nhóm vào ngày đầu, ôn thẻ đến hạn
  các ngày sau; đúng/nhớ với xác suất vocab_accuracy.
- Hồ sơ được đánh dấu demo = 1 (giao diện gắn nhãn "Hồ sơ mẫu — người học giả lập").
Từ chối chạy vào data/app.db (trừ khi có --allow-main-db).
"""
import argparse
import csv
import random
import sqlite3
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import clock, journey  # noqa: E402
from src.bank.answers import right_answer, wrong_answer  # noqa: E402
from src.bkt.store import save_diagnosis  # noqa: E402
from src.config import load_env, load_settings  # noqa: E402
from src.db import connect, create_schema  # noqa: E402
from src.kc.graph import SkillGraph  # noqa: E402
from src.personal import review  # noqa: E402
from src.personal.quiz import QuizSession  # noqa: E402
from src.planner.path import ExerciseBank  # noqa: E402
from src.prompts import ELLIPSE  # noqa: E402
from src.sim.learner import SimLearner  # noqa: E402
from src.vocab import cards as vocab_cards  # noqa: E402
from src.vocab.groups import build_groups  # noqa: E402
from src.vocab.session import VocabSession  # noqa: E402

MAIN_DB = ROOT / "data" / "app.db"
VOCAB_ACCURACY = 0.7          # tỉ lệ trả lời đúng / tự đánh giá "nhớ" của người học giả lập phần từ vựng


def seed_vocab(con: sqlite3.Connection, user: str, cfg: dict, rng: random.Random, days: list[date]) -> dict:
    """Hai nhóm A2 đầu: ngày đầu học thẻ mới và làm một lượt mỗi nhóm; các ngày sau ôn thẻ đến hạn (đồng hồ giả)."""
    v, intervals = cfg["vocab"], cfg["personal"]["review"]["intervals_days"]
    if not con.execute("SELECT 1 FROM vocab_example LIMIT 1").fetchone():
        return {"sessions": 0, "cards": 0, "reviews": 0}
    groups = [g for g in build_groups(con, int(v["group_size"]), v["levels"]) if g["level"] == "A2"][:2]
    clock.set_now(datetime.combine(days[0], time(20, 0)))
    sessions = 0
    for g in groups:
        for w in g["words"]:
            vocab_cards.rate(con, user, w, rng.random() < VOCAB_ACCURACY, intervals)
        s = VocabSession.start(con, user, g, cfg)
        while s.current() is not None:
            it = s.pending_item()
            ok = rng.random() < VOCAB_ACCURACY
            if it["type"] == "mcq4":
                i = it["options"].index(it["answer"])
                s.submit(i if ok else (i + 1) % len(it["options"]))
            else:
                s.submit(it["answer"][0] if ok else "x")
            s.next()
        sessions += 1
    reviews = 0
    for d in days[1:]:
        clock.set_now(datetime.combine(d, time(20, 30)))
        for w in vocab_cards.due_words(con, user, int(v["max_due_cards"])):
            vocab_cards.rate(con, user, w, rng.random() < VOCAB_ACCURACY + 0.1, intervals)
            reviews += 1
    n = con.execute("SELECT COUNT(*) FROM vocab_card WHERE user_id = ?", (user,)).fetchone()[0]
    return {"sessions": sessions, "cards": n, "reviews": reviews}


def pick_essays(path: Path, n_checkpoints: int, rng: random.Random, min_words: int, max_words: int) -> list[dict]:
    """Bài đầu + n bài kiểm tra (cùng Overall với bài đầu nếu đủ, mỗi bài một đề khác)."""
    with open(path, encoding="utf-8", newline="") as f:
        rows = [r for r in csv.DictReader(f) if min_words <= len(r["full_text"].split()) <= max_words]
    first = rng.choice(rows)
    same = [r for r in rows if r["Overall"] == first["Overall"] and r is not first]
    out, used = [first], {first["prompt"]}
    for pool in (same, rows):
        cand = [r for r in pool if r["prompt"] not in used]
        rng.shuffle(cand)
        for r in cand:
            if len(out) > n_checkpoints:
                break
            if r["prompt"] not in used:
                out.append(r)
                used.add(r["prompt"])
    if len(out) <= n_checkpoints:
        raise SystemExit(f"Không đủ bài ELLIPSE khác đề cho {n_checkpoints} bài kiểm tra")
    return out


def seed(con: sqlite3.Connection, user: str, stages: int, seed: int, scorer, graph: SkillGraph, cfg: dict,
         corrector=None, essays_csv: Path = ELLIPSE, days_per_stage: int = 2, start: datetime | None = None) -> dict:
    """Người học giả lập học nhiều ngày (đồng hồ giả): bài viết đầu + bài kiểm tra đầu vào, mỗi chặng một ngày rồi
    bài kiểm tra cuối chặng vào hôm sau, chặng kế tiếp cách `days_per_stage` ngày; đầu mỗi ngày học làm lượt ôn nếu có
    kỹ năng đến hạn. `start` mặc định: lùi đủ số ngày để ngày cuối là hôm nay."""
    if start is None:
        start = datetime.combine(date.today() - timedelta(days=stages * days_per_stage), time(9, 0))
    try:
        return _seed(con, user, stages, seed, scorer, graph, cfg, corrector, essays_csv, days_per_stage, start)
    finally:
        clock.set_now(None)


def _seed(con, user, stages, seed, scorer, graph, cfg, corrector, essays_csv, days_per_stage, start) -> dict:
    if con.execute("SELECT 1 FROM essay WHERE user_id = ? LIMIT 1", (user,)).fetchone():
        raise SystemExit(f"Hồ sơ “{user}” đã có dữ liệu; xóa bằng scripts/purge_users.py trước.")
    rng = random.Random(seed)
    ui = cfg["ui"]
    essays = pick_essays(Path(essays_csv), stages, rng, ui["essay_min_words"], ui["essay_max_words"])

    def grade(text):
        try:
            scores = scorer.score(text)
            diag = None
            if corrector is not None:
                from src.diagnosis.service import diagnose_essay
                diag = diagnose_essay(text, scores, corrector, cfg)
        except (RuntimeError, OSError, ValueError) as e:
            if corrector is None:
                raise
            raise SystemExit(f"Máy phục vụ lỗi giữa chừng ({e}). DB có thể đã ghi dở: chép lại data/app.db sang "
                             "DB demo rồi chạy lại khi máy phục vụ ổn định.")
        return scores, diag

    now = [start]

    def at(dt: datetime) -> None:
        now[0] = dt
        clock.set_now(dt)

    def tick() -> None:
        at(now[0] + timedelta(minutes=2))

    def run_quiz(kind: str) -> dict:
        q = QuizSession.start(con, user, kind, settings=cfg, bank=bank)
        while (cur := q.current()) is not None:
            ex = cur["exercise"]
            ok = learner.answer(cur["kc"], ex["type"], rng)
            q.submit(right_answer(ex) if ok else wrong_answer(ex))
            learner.practice(cur["kc"])
            q.next()
            tick()
        return q.summary()

    def reviews_due() -> int:
        if not review.due_kcs(con, user, int(cfg["personal"]["review"]["max_kcs"])):
            return 0
        run_quiz("review")
        return 1

    at(start)
    scores0, diag0 = grade(essays[0]["full_text"])
    with con:
        con.execute("INSERT OR REPLACE INTO profile(user_id, demo) VALUES (?, 1)", (user,))
    save_diagnosis(con, user, essays[0]["full_text"], scores0, prompt=essays[0]["prompt"],
                   mastery=diag0["mastery"] if diag0 else None, diag=diag0)
    learner = SimLearner(scores0, rng, graph, cfg)
    bank = ExerciseBank.from_db(con)
    tick()
    placement = run_quiz("placement")
    correct_seq, all_scores, n_reviews = [], [scores0], 0
    for i in range(stages):
        if i > 0:
            at(datetime.combine((start + timedelta(days=i * days_per_stage)).date(), time(9, 0)))
            n_reviews += reviews_due()
        s = journey.start_stage(con, user, bank=bank, settings=cfg)
        while (cur := s.current()) is not None:
            ex = cur["exercise"]
            ok = learner.answer(cur["kc"], ex["type"], rng)
            s.submit(right_answer(ex) if ok else wrong_answer(ex))
            learner.practice(cur["kc"])
            s.next()
            tick()
            correct_seq.append(ok)
        at(datetime.combine((now[0] + timedelta(days=1)).date(), time(19, 0)))   # bài kiểm tra cuối chặng: hôm sau
        n_reviews += reviews_due()
        e = essays[i + 1]
        sc, dg = grade(e["full_text"])
        journey.save_checkpoint(con, user, e["full_text"], sc, e["prompt"], diag=dg)
        all_scores.append(sc)
    last = now[0].date()
    vocab = seed_vocab(con, user, cfg, rng, [start.date() + timedelta(days=i)
                                             for i in range((last - start.date()).days + 1)])
    return {"user": user, "stages": stages, "correct": correct_seq, "scores": all_scores,
            "essays": [e["text_id_kaggle"] for e in essays], "placement": placement, "reviews": n_reviews,
            "vocab": vocab}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True)
    ap.add_argument("--user", default="Hồ sơ mẫu")
    ap.add_argument("--stages", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--days-per-stage", type=int, default=2, help="số ngày giữa hai chặng (đồng hồ giả)")
    ap.add_argument("--serve", action="store_true", help="chấm và chẩn đoán qua máy phục vụ (TLCN_SERVE_URL)")
    ap.add_argument("--allow-main-db", action="store_true")
    a = ap.parse_args(argv)
    db = Path(a.db) if Path(a.db).is_absolute() else ROOT / a.db
    if db.resolve() == MAIN_DB.resolve() and not a.allow_main_db:
        raise SystemExit("Không chạy vào data/app.db: chép sang bản sao (ví dụ data/demo.db) rồi chạy lại.")
    if not db.exists():
        raise SystemExit(f"Không tìm thấy {db}; chép data/app.db sang đó trước.")
    cfg = load_settings()
    corrector = None
    if a.serve:
        load_env()
        from src.diagnosis.service import serve_from_config, serve_health_problem
        serve = serve_from_config(cfg)
        if serve is None:
            raise SystemExit("--serve cần TLCN_SERVE_URL (hoặc serve.url trong settings.yaml)")
        problem = serve_health_problem(serve)        # kiểm trước khi ghi gì vào DB
        if problem:
            raise SystemExit(problem)
        scorer, corrector = serve.scorer, serve.corrector
    else:
        from src.scoring.model import get_scorer
        scorer = get_scorer()
    con = connect(db)
    create_schema(con)
    out = seed(con, a.user, a.stages, a.seed, scorer, SkillGraph(), cfg, corrector=corrector,
               days_per_stage=a.days_per_stage)
    acc = sum(out["correct"]) / len(out["correct"]) if out["correct"] else 0
    print(f"Hồ sơ “{out['user']}”: {out['stages']} chặng, {len(out['correct'])} bài luyện, đúng {acc:.0%}; "
          f"kiểm tra đầu vào {out['placement']['correct']}/{out['placement']['n']}, {out['reviews']} lượt ôn; "
          f"từ vựng {out['vocab']['sessions']} lượt học, {out['vocab']['cards']} thẻ, {out['vocab']['reviews']} lần ôn thẻ")
    for i, sc in enumerate(out["scores"]):
        label = "bài đầu" if i == 0 else f"kiểm tra chặng {i}"
        print(f"  {label:<18} " + " ".join(f"{c[:4]} {v:.2f}" for c, v in sc.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
