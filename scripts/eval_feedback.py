"""Chấm chất lượng phản hồi của trợ lý: sinh 100 phản hồi (4 loại) bằng đúng code của ứng dụng, xuất bảng chấm
cho hai người chấm, tổng hợp điểm và hệ số đồng thuận (kappa).

    python scripts/eval_feedback.py --generate     # cần máy phục vụ; ghi items + bảng chấm
    python scripts/eval_feedback.py --summarize    # sau khi chấm xong hai bảng

Kế hoạch chốt trước: data/curated/feedback_eval_plan.yaml; hướng dẫn chấm: data/curated/feedback_rubric.md.
Không dùng W&I/FCE/British Council (người chấm thứ hai là người ngoài): bài tập Bissonnette, bài viết ELLIPSE, câu hỏi
và hội thoại tự soạn. Đọc DB qua một bản sao tạm (không ghi gì vào DB của ứng dụng).
Ra: data/processed/feedback_eval/items.jsonl (100 phản hồi kèm đầu vào), .local/feedback_eval/nguoi_cham_1.csv
(100 dòng), nguoi_cham_2.csv (30 dòng), rồi data/processed/feedback_eval/summary.json.
"""
import argparse
import csv
import json
import random
import shutil
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PLAN = ROOT / "data" / "curated" / "feedback_eval_plan.yaml"
RUBRIC = ROOT / "data" / "curated" / "feedback_rubric.md"
ITEMS = ROOT / "data" / "processed" / "feedback_eval" / "items.jsonl"
SUMMARY = ROOT / "data" / "processed" / "feedback_eval" / "summary.json"
SHEETS = ROOT / ".local" / "feedback_eval"
SHEET_A, SHEET_B = SHEETS / "nguoi_cham_1.csv", SHEETS / "nguoi_cham_2.csv"

CRITERIA = ["dung", "lien_quan", "ro_rang", "huu_ich"]
SCORE_FIELDS = [*CRITERIA, "co_thong_tin_sai", "ghi_chu"]
SHEET_FIELDS = ["ma", "loai", "ngu_canh", "nguoi_hoc", "phan_hoi", *SCORE_FIELDS]
GROUP = {"explain_exercise": "explain", "explain_essay": "explain", "followup": "followup", "knowledge": "knowledge",
         "roleplay": "practice", "side": "practice"}
GROUP_VI = {"explain": "Giải thích lỗi", "followup": "Hỏi lại", "knowledge": "Hỏi kiến thức", "practice": "Thực hành"}
SHAREABLE_BOOKS = {"bissonnette"}


def load_plan(path: Path = PLAN) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def shareable_exercise(source: str | None) -> bool:
    """Chỉ bài từ sách chia sẻ được (Bissonnette); loại W&I, FCE, British Council."""
    try:
        src = json.loads(source or "{}")
    except json.JSONDecodeError:
        return False
    return src.get("book") in SHAREABLE_BOOKS


# --- kappa ------------------------------------------------------------------------------------------------------------
def weighted_kappa(a: list, b: list, labels: list, weights: str = "quadratic") -> float | None:
    """Kappa của hai người chấm trên cùng các mục. quadratic: trọng số (i-j)²/(K-1)² (thang thứ bậc 1–5);
    nominal: kappa Cohen thường. Không có biến thiên (kỳ vọng bất đồng = 0) → None."""
    assert len(a) == len(b) and a
    idx = {v: i for i, v in enumerate(labels)}
    k, n = len(labels), len(a)
    obs = [[0.0] * k for _ in range(k)]
    for x, y in zip(a, b):
        obs[idx[x]][idx[y]] += 1 / n
    pa = [sum(obs[i][j] for j in range(k)) for i in range(k)]
    pb = [sum(obs[i][j] for i in range(k)) for j in range(k)]

    def w(i, j):
        if weights == "nominal":
            return 0.0 if i == j else 1.0
        return (i - j) ** 2 / (k - 1) ** 2

    wo = sum(w(i, j) * obs[i][j] for i in range(k) for j in range(k))
    we = sum(w(i, j) * pa[i] * pb[j] for i in range(k) for j in range(k))
    return None if we == 0 else 1 - wo / we


# --- bảng chấm --------------------------------------------------------------------------------------------------------
def grader_sheets(items: list[dict], plan: dict) -> tuple[list[dict], list[dict]]:
    """Người chấm 1: cả 100 mục, xáo theo seed, mã ngẫu nhiên. Người chấm 2: per_type mục mỗi nhóm, lấy theo seed,
    cùng mã; không có điểm của người chấm 1. Chỉ các cột hiển thị (không lộ loại chi tiết, nguồn, meta)."""
    rng = random.Random(f"{plan['seed']}:sheets")
    order = list(items)
    rng.shuffle(order)
    codes = rng.sample(range(100, 1000), len(order))
    rows = []
    for it, c in zip(order, codes):
        rows.append({"ma": f"P{c}", "loai": GROUP_VI[GROUP[it["kind"]]], "ngu_canh": it["context"],
                     "nguoi_hoc": it["learner"], "phan_hoi": it["response"], **{f: "" for f in SCORE_FIELDS}})
    by = defaultdict(list)
    for r in rows:
        by[r["loai"]].append(r)
    second = []
    for g, n in plan["second_grader"]["per_type"].items():
        second += rng.sample(by[GROUP_VI[g]], n)
    pos = {r["ma"]: i for i, r in enumerate(rows)}
    second.sort(key=lambda r: pos[r["ma"]])
    return rows, [dict(r) for r in second]


def write_sheet(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:       # utf-8-sig: Excel mở đúng dấu tiếng Việt
        w = csv.DictWriter(f, SHEET_FIELDS)
        w.writeheader()
        w.writerows(rows)


def read_sheet(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        sample = f.read(4096)
        f.seek(0)
        delim = ";" if sample.count(";") > sample.count(",") else ","       # Excel tiếng Việt hay lưu bằng dấu ;
        return list(csv.DictReader(f, delimiter=delim))


# --- tổng hợp ---------------------------------------------------------------------------------------------------------
def _parse(r: dict) -> dict | None:
    """Điểm hợp lệ của một dòng; None nếu chưa chấm đủ; ValueError nếu có giá trị ngoài thang."""
    vals = [str(r.get(c, "")).strip() for c in CRITERIA]
    flag = str(r.get("co_thong_tin_sai", "")).strip().lower()
    if not all(vals) or not flag:
        return None
    if any(v not in {"1", "2", "3", "4", "5"} for v in vals) or flag not in ("c", "k"):
        raise ValueError(r.get("ma"))
    return {**{c: int(v) for c, v in zip(CRITERIA, vals)}, "co_thong_tin_sai": flag}


def _scores(rows: list[dict]) -> tuple[dict[str, dict], list[str]]:
    out, bad = {}, []
    for r in rows:
        try:
            s = _parse(r)
        except ValueError:
            bad.append(r.get("ma"))
            continue
        if s is not None:
            out[r["ma"]] = {**s, "loai": r["loai"]}
    return out, bad


def summarize(sheet_a: list[dict], sheet_b: list[dict], plan: dict) -> dict:
    th = plan["thresholds"]
    sa, bad = _scores(sheet_a)
    sb, bad_b = _scores(sheet_b)
    n = len(sa)
    mean = {c: sum(s[c] for s in sa.values()) / n if n else None for c in CRITERIA}
    false_rate = sum(s["co_thong_tin_sai"] == "c" for s in sa.values()) / n if n else None
    by_group = {}
    for g in GROUP_VI.values():
        gs = [s for s in sa.values() if s["loai"] == g]
        by_group[g] = {"n": len(gs), **{c: sum(s[c] for s in gs) / len(gs) if gs else None for c in CRITERIA},
                       "false_rate": sum(s["co_thong_tin_sai"] == "c" for s in gs) / len(gs) if gs else None}
    both = [m for m in sb if m in sa]
    kappa = None
    if both:
        kappa = {c: weighted_kappa([sa[m][c] for m in both], [sb[m][c] for m in both], [1, 2, 3, 4, 5])
                 for c in CRITERIA}
        kappa["co_thong_tin_sai"] = weighted_kappa([sa[m]["co_thong_tin_sai"] for m in both],
                                                   [sb[m]["co_thong_tin_sai"] for m in both], ["c", "k"],
                                                   weights="nominal")
    passed = {"mean": {c: (mean[c] is not None and mean[c] >= th["mean_min"]) for c in CRITERIA},
              "false_rate": false_rate is not None and false_rate <= th["false_rate_max"],
              "kappa_target": None if kappa is None else {c: (v is not None and v >= th["kappa_target"])
                                                          for c, v in kappa.items()}}
    return {"n_graded": n, "n_rows": len(sheet_a), "invalid": bad, "invalid_second": bad_b, "mean": mean,
            "false_rate": false_rate, "by_group": by_group, "n_overlap": len(both), "kappa": kappa,
            "thresholds": th, "passed": passed}


# --- sinh phản hồi (cần máy phục vụ) ----------------------------------------------------------------------------------
def _ellipse_essays(plan: dict) -> list[dict]:
    import pandas as pd
    df = pd.read_csv(ROOT / "data" / "raw" / "ellipse" / "ELLIPSE_Final_github_train.csv", usecols=["text_id_kaggle",
                                                                                                   "full_text"])
    df = df[df["full_text"].str.split().str.len() <= int(plan["ellipse_max_words"])]
    pick = df.sample(n=int(plan["ellipse_essays"]), random_state=int(plan["seed"]))
    return [{"id": str(r.text_id_kaggle), "text": " ".join(str(r.full_text).split())} for r in pick.itertuples()]


def _strip(text: str) -> str:
    return (text or "").strip()


def generate(plan: dict) -> int:
    from scripts.eval_essay_explain import select_edits
    from server.routers.roleplay import _side_answerer, error_finder
    from src import config
    from src.bank.answers import wrong_answer
    from src.bkt.store import load_exercise
    from src.chat import roleplay as rp
    from src.chat.bot import ChatBot
    from src.chat.context import edit_context, exercise_context, format_answer, format_key
    from src.chat.intent import load_rules
    from src.chat.refs import edit_objects
    from src.chat.tutor import respond
    from src.db import connect
    from src.diagnosis.service import serve_from_config
    from src.kb.search import build_index
    from scripts.eval_talk_goals import SETS, load_cases

    if not plan.get("confirmed"):
        print("Kế hoạch chưa chốt (confirmed: true).")
        return 2
    config.load_env()
    settings = config.load_settings()
    serve = serve_from_config(settings)
    if serve is None:
        print("Cần máy phục vụ: bật notebooks/model_serve.ipynb và đặt TLCN_SERVE_URL.")
        return 1
    tmp = Path(tempfile.mkdtemp()) / "feedback_eval.db"
    shutil.copy(config.db_path(), tmp)                     # đọc qua bản sao: không ghi gì vào DB của ứng dụng
    con = connect(tmp)
    kcs = {k["code"]: k for k in config.load_kcs()}
    bot, rules = ChatBot(llm=serve.chat, cfg=settings["chat"]), load_rules()
    index_all = build_index(con, settings, include_unreviewed=True)
    counts, seed, out = plan["counts"], plan["seed"], []

    def add(kind, context, learner, response, meta):
        out.append({"id": f"{kind}-{len([x for x in out if x['kind'] == kind]) + 1}", "kind": kind,
                    "context": context, "learner": learner, "response": _strip(response), "meta": meta})
        print(f"  {len(out)}/100 {kind}", flush=True)

    # 1. giải thích lỗi — bài Bissonnette, người học trả lời sai
    ids = [r[0] for r in con.execute("SELECT id, source FROM exercise WHERE owner_user_id IS NULL AND type != 'order'"
                                     " ORDER BY id").fetchall() if shareable_exercise(r[1])]
    for eid in random.Random(f"{seed}:exercise").sample(ids, counts["explain_exercise"]):
        ex = load_exercise(con, eid)
        ans = wrong_answer(ex)
        text, src = bot.explain(exercise_context(ex, answer=ans, correct=False))
        add("explain_exercise", f"Bài tập: {ex['prompt']}" + (f"\nLựa chọn: {' | '.join(ex['options'])}"
                                                               if ex.get("options") else "")
            + f"\nĐáp án đúng: {format_key(ex)}", f"Câu trả lời của người học: {format_answer(ex, ans)}", text,
            {"exercise_id": eid, "kc": ex["kc"], "type": ex["type"], "source": src})

    # 2. giải thích lỗi + hỏi lại — bài viết ELLIPSE, Qwen + ERRANT như trang phân tích
    find = error_finder(serve)
    essays = []
    for e in _ellipse_essays(plan):
        essays.append({**e, "edits": find(e["text"])})
        print(f"  chẩn đoán ELLIPSE {len(essays)}/{plan['ellipse_essays']}", flush=True)
    picked = select_edits(essays, max(counts["explain_essay"], counts["followup"]), seed)   # 12 đầu dùng cho cả hai
    questions = plan["followup_questions"]
    for i, p in enumerate(picked):
        es = next(e for e in essays if e["id"] == p["essay_id"])
        ctx = edit_context(es["text"], p["edit"], kcs)
        explanation, src = bot.explain_essay(ctx)
        shown = f"Câu của người học: {ctx['sentence']}\nChỗ sửa: {ctx['orig'] or '(thêm)'} → {ctx['correction'] or '(bỏ)'}"
        if i < counts["explain_essay"]:
            add("explain_essay", shown, "Người học bấm “Giải thích” lỗi này.", explanation,
                {"essay": es["id"], "kc": p["kc"], "source": src})
        objects = edit_objects(es["text"], es["edits"], kcs)
        n = p["index"] + 1                                  # edit_objects đánh số 1…n theo thứ tự chỉnh sửa
        q = questions[i % len(questions)]
        history = [{"role": "user", "text": f"Giải thích lỗi số {n}"}, {"role": "assistant", "text": explanation}]
        reply = respond(q, mode="essay", user_id="feedback-eval", context_text="Bài viết của người học (đánh giá).",
                        objects=objects, focus=n, history=history, summary=None, answer_keys=[], con=con,
                        index_all=index_all, bot=bot, settings=settings, rules=rules, focus_explicit=True)
        if len([x for x in out if x["kind"] == "followup"]) < counts["followup"]:
            add("followup", f"{shown}\nTrợ lý vừa giải thích: {_strip(explanation)}", q, reply.text,
                {"essay": es["id"], "kc": p["kc"], "intent": reply.meta.get("intent"), "source": reply.source})

    # 3. hỏi kiến thức — câu hỏi tự soạn của bộ đo tìm kiếm
    qs = yaml.safe_load((ROOT / "data" / "curated" / "kb_eval_questions.yaml").read_text(encoding="utf-8"))
    for q in random.Random(f"{seed}:knowledge").sample(qs, counts["knowledge"]):
        reply = respond(q["q"], mode="tutor", user_id="feedback-eval", context_text="Người học (đánh giá).",
                        objects=[], focus=None, history=[], summary=None, answer_keys=[], con=con,
                        index_all=index_all, bot=bot, settings=settings, rules=rules)
        add("knowledge", "Người học hỏi trợ lý ở trang Trợ lý.", q["q"], reply.text,
            {"group": q["group"], "intent": reply.meta.get("intent"), "source": reply.source})

    # 4. thực hành — câu đóng vai sau một lượt người học (hội thoại tự soạn), câu hỏi phụ tiếng Việt
    situations = rp.load_situations(settings)
    cases = load_cases(SETS["v1"]) + load_cases(SETS["v2"])
    rng = random.Random(f"{seed}:roleplay")
    for c in rng.sample(cases, counts["roleplay"]):
        turns = [{"role": r, "text": t, "side": 0} for r, t in c["turns"]]
        users = [i for i, t in enumerate(turns) if t["role"] == "user"]
        k = rng.choice(users)
        sit = situations[c["situation"]]
        msgs = rp.role_messages(sit, turns[:k + 1], settings)
        reply = rp.clean_reply(serve.chat(msgs, max_new_tokens=int(settings["roleplay"]["max_new_tokens"])),
                               int(settings["roleplay"]["max_reply_chars"]))
        shown = "\n".join(("Người học: " if t["role"] == "user" else "Trợ lý: ") + t["text"] for t in turns[:k])
        add("roleplay", f"Tình huống ({sit['cefr']}): {sit['title_vi']}; trợ lý đóng vai {sit['role_vi']}.\n{shown}",
            turns[k]["text"], reply, {"case": c["id"], "turn": k})
    side = _side_answerer(con, index_all, bot, settings)
    for s in plan["side_questions"][:counts["side"]]:
        sit = situations[s["situation"]]
        text, src = side(s["question"], sit)
        add("side", f"Đang đóng vai: {sit['title_vi']} ({sit['cefr']}); người học hỏi phụ bằng tiếng Việt.",
            s["question"], text, {"situation": s["situation"], "source": src})
    con.close()

    assert len(out) == 100, len(out)
    ITEMS.parent.mkdir(parents=True, exist_ok=True)
    ITEMS.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in out), encoding="utf-8")
    a, b = grader_sheets(out, plan)
    write_sheet(SHEET_A, a)
    write_sheet(SHEET_B, b)
    shutil.copy(RUBRIC, SHEETS / "huong_dan_cham.md")
    print(f"Đã ghi {ITEMS.relative_to(ROOT)} và bảng chấm trong {SHEETS.relative_to(ROOT)} "
          f"(nguoi_cham_1.csv: 100 dòng, nguoi_cham_2.csv: 30 dòng, huong_dan_cham.md).")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--generate", action="store_true")
    ap.add_argument("--summarize", action="store_true")
    a = ap.parse_args(argv)
    plan = load_plan()
    if a.generate:
        return generate(plan)
    if a.summarize:
        res = summarize(read_sheet(SHEET_A), read_sheet(SHEET_B) if SHEET_B.exists() else [], plan)
        SUMMARY.parent.mkdir(parents=True, exist_ok=True)
        SUMMARY.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
