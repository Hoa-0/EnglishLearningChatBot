"""Chấm chất lượng phản hồi của trợ lý: sinh 100 phản hồi (4 loại) bằng đúng code của ứng dụng, xuất bảng chấm
cho hai người chấm, tổng hợp điểm và hệ số đồng thuận (kappa).

    python scripts/eval_feedback.py --generate     # cần máy phục vụ; ghi items + bảng chấm
    python scripts/eval_feedback.py --summarize    # sau khi chấm xong hai bảng
    python scripts/eval_feedback.py --rerun        # chấm lại (data/curated/feedback_rerun_plan.yaml): sinh lại lời giải
                                                   # thích lỗi bài viết, hỏi lại, câu hỏi kiến thức bằng code hiện tại
    python scripts/eval_feedback.py --summarize-rerun   # so trước/sau theo cặp với điểm người chấm 1 của lần đầu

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
RERUN_PLAN = ROOT / "data" / "curated" / "feedback_rerun_plan.yaml"
RERUN_DIR = ROOT / "data" / "processed" / "feedback_eval" / "rerun"
RERUN_SHEETS = SHEETS / "rerun"

CRITERIA = ["dung", "lien_quan", "ro_rang", "huu_ich"]
SCORE_FIELDS = [*CRITERIA, "co_thong_tin_sai", "ghi_chu"]
SHEET_FIELDS = ["ma", "loai", "ngu_canh", "nguoi_hoc", "phan_hoi", *SCORE_FIELDS]
GROUP = {"explain_exercise": "explain", "explain_essay": "explain", "followup": "followup", "knowledge": "knowledge",
         "roleplay": "practice", "side": "practice"}
GROUP_VI = {"explain": "Giải thích lỗi", "followup": "Hỏi lại", "knowledge": "Hỏi kiến thức", "practice": "Thực hành"}
SHAREABLE_BOOKS = {"bissonnette"}


def load_plan(path: Path = PLAN) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def load_rerun_plan(path: Path = RERUN_PLAN) -> dict:
    """Kế hoạch chấm lại; seed, số mục, câu hỏi thêm lấy từ kế hoạch lần đầu."""
    rp = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return rp


def pair_key(item: dict) -> tuple:
    """Khóa so khớp một mục chấm lại với mục cũ: câu + chỗ sửa (hai dòng đầu ngữ cảnh, bỏ lời giải thích trước đó vì
    lời đó đổi theo code mới) và câu của người học; câu hỏi kiến thức: câu hỏi."""
    if item["kind"] == "knowledge":
        return (item["kind"], item["learner"])
    return (item["kind"], "\n".join(item["context"].splitlines()[:2]), item["learner"])


def match_old(new: list[dict], old: list[dict], kinds: list[str] | None = None) -> list[str]:
    """id các mục cũ (thuộc `kinds`, mặc định các loại có trong `new`) không có mục mới khớp; rỗng = khớp hết."""
    kinds = set(kinds) if kinds else {x["kind"] for x in new}
    by_id = {x["id"]: x for x in new}
    return [o["id"] for o in old if o["kind"] in kinds
            and (o["id"] not in by_id or pair_key(by_id[o["id"]]) != pair_key(o))]


def _meta(item: dict) -> dict:
    import ast
    m = item.get("meta") or {}
    return m if isinstance(m, dict) else ast.literal_eval(m)


def rebuild_edit(text: str, old: dict) -> dict:
    """Dựng lại chỉnh sửa của một mục cũ (giải thích lỗi bài viết / hỏi lại) trong bài `text` từ dữ liệu đã lưu: câu,
    chỗ sửa, câu sau khi sửa (trong lời giải thích cũ) và KC. Vị trí ký tự lấy theo khác biệt giữa câu và câu đã sửa.
    Không dựng được → ValueError."""
    import difflib
    import re
    lines = old["context"].splitlines()
    sentence = lines[0].removeprefix("Câu của người học: ")
    m = re.match(r"Chỗ sửa: (.*) → (.*)$", lines[1])
    if not m:
        raise ValueError(f"không đọc được chỗ sửa: {lines[1]!r}")
    orig = "" if m.group(1) == "(thêm)" else m.group(1)
    corr = "" if m.group(2) == "(bỏ)" else m.group(2)
    src = old["response"] if old["kind"] == "explain_essay" else old["context"]
    cm = re.search(r"Câu sau khi sửa: “(.*?)”", src, re.S)
    s0 = text.find(sentence)
    if not cm or s0 < 0:
        raise ValueError("không tìm thấy câu hoặc câu sau khi sửa")
    ops = [o for o in difflib.SequenceMatcher(None, sentence, cm.group(1), autojunk=False).get_opcodes() if o[0] != "equal"]
    if not ops:
        raise ValueError("câu và câu sau khi sửa giống nhau")
    i1, i2 = ops[0][1], ops[-1][2]
    if orig:
        starts = [k for k in range(len(sentence)) if sentence.startswith(orig, k) and k <= i2 and k + len(orig) >= i1]
        if not starts:
            raise ValueError(f"không thấy {orig!r} ở chỗ khác biệt")
        pos = min(starts, key=lambda k: abs(k - i1))
    else:
        pos = i1
    return {"orig": orig, "correction": corr, "kc": _meta(old).get("kc"), "type": None,
            "char_start": s0 + pos, "char_end": s0 + pos + len(orig)}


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


def rerun_sheets(items: list[dict], rplan: dict, seed) -> tuple[list[dict], list[dict]]:
    """Như grader_sheets cho lần chấm lại: mã "R…" (khác lần đầu), người chấm 2 theo second_grader của kế hoạch chấm lại."""
    rng = random.Random(f"{seed}:rerun-sheets")
    order = list(items)
    rng.shuffle(order)
    codes = rng.sample(range(100, 1000), len(order))
    rows = [{"ma": f"R{c}", "loai": GROUP_VI[GROUP[it["kind"]]], "ngu_canh": it["context"], "nguoi_hoc": it["learner"],
             "phan_hoi": it["response"], **{f: "" for f in SCORE_FIELDS}} for it, c in zip(order, codes)]
    by = defaultdict(list)
    for r in rows:
        by[r["loai"]].append(r)
    second = []
    for g, n in rplan["second_grader"]["per_type"].items():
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


def compare_rerun(new: dict[str, dict], old: dict[str, dict]) -> dict:
    """Điểm theo id mục (người chấm 1) → theo nhóm: trung bình trước/sau trên các mục có cả hai, tỉ lệ có thông tin sai
    trước/sau, số mục hết sai (false_fixed) và mới sai (false_new)."""
    out = {}
    for g in dict.fromkeys(s["loai"] for s in new.values()):
        ids = [i for i, s in new.items() if s["loai"] == g and i in old]
        if not ids:
            continue
        def stats(src):
            return {**{c: sum(src[i][c] for i in ids) / len(ids) for c in CRITERIA},
                    "false_rate": sum(src[i]["co_thong_tin_sai"] == "c" for i in ids) / len(ids)}
        out[g] = {"n": len(ids), "before": stats(old), "after": stats(new),
                  "false_fixed": sum(old[i]["co_thong_tin_sai"] == "c" and new[i]["co_thong_tin_sai"] == "k" for i in ids),
                  "false_new": sum(old[i]["co_thong_tin_sai"] == "k" and new[i]["co_thong_tin_sai"] == "c" for i in ids)}
    return out


def scores_by_item(sheet: list[dict], items: list[dict], codes_of) -> dict[str, dict]:
    """Điểm hợp lệ của một bảng chấm, đổi mã → id mục theo `codes_of(items)` (danh sách dòng có mã, cùng thứ tự)."""
    rows = codes_of(items)
    code_to_id = {}
    for r in rows:
        it = next(x for x in items if x["context"] == r["ngu_canh"] and x["learner"] == r["nguoi_hoc"]
                  and x["response"] == r["phan_hoi"])
        code_to_id[r["ma"]] = it["id"]
    sc, _ = _scores(sheet)
    return {code_to_id[m]: s for m, s in sc.items() if m in code_to_id}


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


def _essay_items(plan, serve, con, kcs, bot, rules, index_all, settings, add) -> None:
    """Giải thích lỗi bài viết (counts.explain_essay mục đầu) và hỏi lại (counts.followup) trên bài ELLIPSE."""
    from scripts.eval_essay_explain import select_edits
    from server.routers.roleplay import error_finder
    from src.chat.context import edit_context
    from src.chat.refs import edit_objects
    from src.chat.tutor import respond
    counts, seed, n_followup = plan["counts"], plan["seed"], [0]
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
        if n_followup[0] < counts["followup"]:
            n_followup[0] += 1
            add("followup", f"{shown}\nTrợ lý vừa giải thích: {_strip(explanation)}", q, reply.text,
                {"essay": es["id"], "kc": p["kc"], "intent": reply.meta.get("intent"), "source": reply.source})


def _essay_items_from_old(old: list[dict], plan, serve, con, kcs, bot, rules, index_all, settings, add) -> None:
    """Như _essay_items nhưng giữ đúng các chỉnh sửa của lần đầu: Qwen sửa cùng bài có thể ra chỉnh sửa khác, nên mỗi
    chỉnh sửa cũ được dựng lại từ dữ liệu đã lưu (rebuild_edit) và kiểm khớp câu, chỗ sửa, câu sau khi sửa. Danh sách
    lỗi khác của bài (số thứ tự, số chỗ cùng kỹ năng) lấy từ lần chẩn đoán mới; chỉnh sửa cũ không còn thì chèn vào."""
    from server.routers.roleplay import error_finder
    from src.chat.context import edit_context
    from src.chat.refs import edit_objects
    from src.chat.tutor import respond
    import re
    texts = {e["id"]: e["text"] for e in _ellipse_essays(plan)}
    find, fresh = error_finder(serve), {}
    for o in old:
        if o["kind"] not in ("explain_essay", "followup"):
            continue
        meta, text = _meta(o), texts[_meta(o)["essay"]]
        edit = rebuild_edit(text, o)
        ctx = edit_context(text, edit, kcs)
        shown = f"Câu của người học: {ctx['sentence']}\nChỗ sửa: {ctx['orig'] or '(thêm)'} → {ctx['correction'] or '(bỏ)'}"
        corr = re.search(r"Câu sau khi sửa: “(.*?)”", o["response"] if o["kind"] == "explain_essay" else o["context"],
                         re.S).group(1)
        if shown != "\n".join(o["context"].splitlines()[:2]) or ctx["corrected_sentence"] != corr:
            raise ValueError(f"dựng lại {o['id']} không khớp")
        explanation, src = bot.explain_essay(ctx)
        if o["kind"] == "explain_essay":
            add("explain_essay", shown, o["learner"], explanation, {"essay": meta["essay"], "kc": meta["kc"], "source": src})
            continue
        if meta["essay"] not in fresh:
            fresh[meta["essay"]] = find(text)
            print(f"  chẩn đoán lại bài {meta['essay']}", flush=True)
        edits = list(fresh[meta["essay"]])
        same = lambda e: (e["char_start"], e["char_end"], e["orig"], e["correction"]) == \
            (edit["char_start"], edit["char_end"], edit["orig"], edit["correction"])   # noqa: E731
        if not any(same(e) for e in edits):
            edits = sorted(edits + [edit], key=lambda e: (e["char_start"], e["char_end"]))
        n = next(i for i, e in enumerate(edits, 1) if same(e))
        history = [{"role": "user", "text": f"Giải thích lỗi số {n}"}, {"role": "assistant", "text": explanation}]
        reply = respond(o["learner"], mode="essay", user_id="feedback-eval",
                        context_text="Bài viết của người học (đánh giá).", objects=edit_objects(text, edits, kcs),
                        focus=n, history=history, summary=None, answer_keys=[], con=con, index_all=index_all, bot=bot,
                        settings=settings, rules=rules, focus_explicit=True)
        add("followup", f"{shown}\nTrợ lý vừa giải thích: {_strip(explanation)}", o["learner"], reply.text,
            {"essay": meta["essay"], "kc": meta["kc"], "intent": reply.meta.get("intent"), "source": reply.source,
             "followup": reply.meta.get("followup"), "llm_role": reply.meta.get("llm_role")})


def _knowledge_items(plan, con, bot, rules, index_all, settings, add) -> None:
    """Câu hỏi kiến thức ở trang Trợ lý: counts.knowledge câu chọn theo seed từ kb_eval_questions.yaml."""
    from src.chat.tutor import respond
    counts, seed = plan["counts"], plan["seed"]
    # 3. hỏi kiến thức — câu hỏi tự soạn của bộ đo tìm kiếm
    qs = yaml.safe_load((ROOT / "data" / "curated" / "kb_eval_questions.yaml").read_text(encoding="utf-8"))
    for q in random.Random(f"{seed}:knowledge").sample(qs, counts["knowledge"]):
        reply = respond(q["q"], mode="tutor", user_id="feedback-eval", context_text="Người học (đánh giá).",
                        objects=[], focus=None, history=[], summary=None, answer_keys=[], con=con,
                        index_all=index_all, bot=bot, settings=settings, rules=rules)
        add("knowledge", "Người học hỏi trợ lý ở trang Trợ lý.", q["q"], reply.text,
            {"group": q["group"], "intent": reply.meta.get("intent"), "source": reply.source})


def _open():
    """(serve, con, kcs, bot, rules, index_all, settings) trên một bản sao tạm của DB; serve None khi không có máy phục vụ."""
    from src import config
    from src.chat.bot import ChatBot
    from src.chat.intent import load_rules
    from src.db import connect
    from src.diagnosis.service import serve_from_config
    from src.kb.search import build_index
    config.load_env()
    settings = config.load_settings()
    serve = serve_from_config(settings)
    if serve is None:
        return (None,) * 7
    tmp = Path(tempfile.mkdtemp()) / "feedback_eval.db"
    shutil.copy(config.db_path(), tmp)                     # đọc qua bản sao: không ghi gì vào DB của ứng dụng
    con = connect(tmp)
    kcs = {k["code"]: k for k in config.load_kcs()}
    bot = ChatBot(llm=serve.chat, cfg=settings["chat"])
    return serve, con, kcs, bot, load_rules(), build_index(con, settings, include_unreviewed=True), settings


NO_SERVE = "Cần máy phục vụ: bật notebooks/model_serve.ipynb và đặt TLCN_SERVE_URL."


def generate(plan: dict) -> int:
    from server.routers.roleplay import _side_answerer
    from src.bank.answers import wrong_answer
    from src.bkt.store import load_exercise
    from src.chat import roleplay as rp
    from src.chat.context import exercise_context, format_answer, format_key
    from scripts.eval_talk_goals import SETS, load_cases

    if not plan.get("confirmed"):
        print("Kế hoạch chưa chốt (confirmed: true).")
        return 2
    serve, con, kcs, bot, rules, index_all, settings = _open()
    if serve is None:
        print(NO_SERVE)
        return 1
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

    _essay_items(plan, serve, con, kcs, bot, rules, index_all, settings, add)
    _knowledge_items(plan, con, bot, rules, index_all, settings, add)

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


def rerun(plan: dict, rplan: dict) -> int:
    """Sinh lại các loại trong rplan.kinds bằng code hiện tại, đúng các mục của lần đầu (cùng seed, bài, chỉnh sửa, câu
    hỏi; chỉnh sửa bài viết dựng lại từ mục cũ vì Qwen sửa lại có thể khác); dừng nếu không khớp. Ghi rerun/items.jsonl và bảng chấm .local/feedback_eval/rerun/."""
    if not rplan.get("confirmed"):
        print(f"Kế hoạch chấm lại chưa chốt ({RERUN_PLAN.relative_to(ROOT)}: confirmed: true).")
        return 2
    serve, con, kcs, bot, rules, index_all, settings = _open()
    if serve is None:
        print(NO_SERVE)
        return 1
    out, total = [], sum(plan["counts"][k] for k in rplan["kinds"])

    def add(kind, context, learner, response, meta):
        out.append({"id": f"{kind}-{len([x for x in out if x['kind'] == kind]) + 1}", "kind": kind,
                    "context": context, "learner": learner, "response": _strip(response), "meta": meta})
        print(f"  {len(out)}/{total} {kind}", flush=True)

    old = [json.loads(line) for line in ITEMS.read_text(encoding="utf-8").splitlines() if line.strip()]
    _essay_items_from_old(old, plan, serve, con, kcs, bot, rules, index_all, settings, add)
    _knowledge_items(plan, con, bot, rules, index_all, settings, add)
    con.close()
    bad = match_old(out, old, rplan["kinds"])
    RERUN_DIR.mkdir(parents=True, exist_ok=True)
    if bad:
        (RERUN_DIR / "items_mismatch.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in out),
                                                       encoding="utf-8")
        print(f"Mục mới không khớp mục cũ: {bad} — không ghi bảng chấm (xem rerun/items_mismatch.jsonl).")
        return 3
    (RERUN_DIR / "items.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in out),
                                           encoding="utf-8")
    a, b = rerun_sheets(out, rplan, plan["seed"])
    write_sheet(RERUN_SHEETS / "nguoi_cham_1.csv", a)
    write_sheet(RERUN_SHEETS / "nguoi_cham_2.csv", b)
    shutil.copy(RUBRIC, RERUN_SHEETS / "huong_dan_cham.md")
    print(f"Đã ghi {(RERUN_DIR / 'items.jsonl').relative_to(ROOT)} và bảng chấm trong "
          f"{RERUN_SHEETS.relative_to(ROOT)} (nguoi_cham_1.csv: {len(a)} dòng, nguoi_cham_2.csv: {len(b)} dòng).")
    return 0


def merge_scores(blank: list[dict], scores: list[dict]) -> list[dict]:
    """Bảng chấm chỉ gồm mã + cột điểm → ghép vào bảng gốc theo mã (giữ loại, ngữ cảnh, phản hồi). Mã lạ → ValueError."""
    by = {r["ma"]: r for r in scores}
    unknown = set(by) - {r["ma"] for r in blank}
    if unknown:
        raise ValueError(f"mã không có trong bảng gốc: {sorted(unknown)}")
    return [{**r, **{f: by[r["ma"]].get(f, "") for f in SCORE_FIELDS}} if r["ma"] in by else dict(r) for r in blank]


def _load_graded(path: Path, blank_path: Path) -> list[dict]:
    rows = read_sheet(path)
    if rows and "phan_hoi" not in rows[0]:                       # chỉ có cột kết quả: ghép với bảng gốc
        rows = merge_scores(read_sheet(blank_path), rows)
    return rows


def summarize_rerun(plan: dict, rplan: dict, sheet_a_path: Path | None = None,
                    sheet_b_path: Path | None = None) -> dict:
    """Tổng hợp lần chấm lại: điểm, kappa (như summarize), riêng nhóm lỗi bài viết (giải thích lỗi + hỏi lại) so ngưỡng,
    và so trước/sau theo cặp với người chấm 1 của lần đầu."""
    new_items = [json.loads(x) for x in (RERUN_DIR / "items.jsonl").read_text(encoding="utf-8").splitlines() if x]
    old_items = [json.loads(x) for x in ITEMS.read_text(encoding="utf-8").splitlines() if x]
    pa, pb = sheet_a_path or RERUN_SHEETS / "nguoi_cham_1.csv", sheet_b_path or RERUN_SHEETS / "nguoi_cham_2.csv"
    sheet_a = _load_graded(pa, RERUN_SHEETS / "nguoi_cham_1.csv")
    sheet_b = _load_graded(pb, RERUN_SHEETS / "nguoi_cham_2.csv") if pb.exists() else []
    res = summarize(sheet_a, sheet_b, rplan)
    new = scores_by_item(sheet_a, new_items, lambda its: rerun_sheets(its, rplan, plan["seed"])[0])
    old = scores_by_item(read_sheet(SHEET_A), old_items, lambda its: grader_sheets(its, plan)[0])
    essay = [s for s in new.values() if s["loai"] in (GROUP_VI["explain"], GROUP_VI["followup"])]
    th = rplan["thresholds"]
    if essay:
        mean = {c: sum(s[c] for s in essay) / len(essay) for c in CRITERIA}
        fr = sum(s["co_thong_tin_sai"] == "c" for s in essay) / len(essay)
        res["essay_errors"] = {"n": len(essay), "mean": mean, "false_rate": fr,
                               "passed": {"mean": {c: v >= th["mean_min"] for c, v in mean.items()},
                                          "false_rate": fr <= th["false_rate_max"]}}
    res["paired"] = compare_rerun(new, old)
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--generate", action="store_true")
    ap.add_argument("--summarize", action="store_true")
    ap.add_argument("--rerun", action="store_true")
    ap.add_argument("--summarize-rerun", action="store_true")
    ap.add_argument("--sheet-a", help="bảng người chấm 1 đã chấm (đủ cột, hoặc chỉ mã + cột điểm)")
    ap.add_argument("--sheet-b", help="bảng người chấm 2 đã chấm")
    a = ap.parse_args(argv)
    plan = load_plan()
    if a.generate:
        return generate(plan)
    if a.rerun:
        return rerun(plan, load_rerun_plan())
    if a.summarize_rerun:
        res = summarize_rerun(plan, load_rerun_plan(), Path(a.sheet_a) if a.sheet_a else None,
                              Path(a.sheet_b) if a.sheet_b else None)
        (RERUN_DIR / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({k: res.get(k) for k in ("n_graded", "essay_errors", "by_group", "kappa", "paired")},
                         ensure_ascii=False, indent=2))
        return 0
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
