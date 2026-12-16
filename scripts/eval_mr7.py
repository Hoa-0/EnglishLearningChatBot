"""MR7 · Đánh giá độ đúng lời giải thích lỗi qua từng bước cải tiến, trên bộ cũ và bộ mới.

    python scripts/eval_mr7.py --build-sets            # bước 0: chọn hai bộ mới (40 bài tập + 40 lỗi bài viết)
    python scripts/eval_mr7.py --run --steps 0 1       # sinh lời giải thích (máy phục vụ), chạy tiếp được nếu ngắt
    python scripts/eval_mr7.py --grading --steps 0 1   # file chấm mù: trộn các bước, bỏ nhãn bước/bộ/cờ
    python scripts/eval_mr7.py --grading --steps 3 --anchor 40   # đợt sau: trộn 40 mục đã chấm để chấm lại
    python scripts/eval_mr7.py --summarize             # sau khi chấm cột correct (1/0) trong grade.csv

Bước = `chat.explain_version` (0: prompt gốc MR6/P2; 1: thêm câu mô tả chỉnh sửa từ ERRANT, nêu loại lỗi trước;
3: thêm quy tắc + ví dụ của thẻ ngữ pháp P4 đã kiểm, chỉ được nêu quy tắc từ đó).

Bộ cũ = đúng các mục đã chấm ở MR6 (data/processed/chat_eval/explain.csv, 40 bài tập) và P2
(.local/essay_explain_eval/explain.csv, 40 lỗi bài viết). Bộ mới chọn cùng cách nhưng seed khác (1), loại mọi mục của
bộ cũ (bài tập trùng id; lỗi bài viết thuộc bài viết đã có trong bộ cũ), rải đều theo KC.

Danh sách mục ghi vào data/curated/mr7_eval_sets.yaml CHỈ gồm id, KC, dạng bài và mã băm nội dung (không có câu chữ
W&I/FCE — dữ liệu dẫn xuất Cambridge không công bố); nội dung đầy đủ để người dùng duyệt ghi vào .local/mr7_eval/.
Bộ chốt (`confirmed: true`) rồi mới chạy; sau đó không sửa prompt theo từng câu của bộ mới.
"""
import argparse
import csv
import hashlib
import json
import random
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SETS = ROOT / "data" / "curated" / "mr7_eval_sets.yaml"
LOCAL = ROOT / ".local" / "mr7_eval"
OLD_EXERCISE = ROOT / "data" / "processed" / "chat_eval" / "explain.csv"
OLD_ESSAY = ROOT / ".local" / "essay_explain_eval" / "explain.csv"
NEW_SEED = 1
N = 40
N_ESSAYS = 150


def digest(*parts) -> str:
    """Mã băm ngắn của nội dung một mục: phát hiện khi kho bài/ERRANT đổi mà id vẫn giữ."""
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


# --- bài tập (MR6) -----------------------------------------------------------------------------
def exercise_item(ex: dict) -> dict:
    return {"id": ex["id"], "kc": ex["kc"], "type": ex["type"],
            "hash": digest(ex["type"], ex["prompt"], ex.get("options"), ex["answer"])}


def sample_exercises(con: sqlite3.Connection, n: int, seed: int, exclude: set[int]) -> list[int]:
    """Như eval_chat.sample_ids (rải đều theo KC) nhưng bỏ bài cá nhân và các id đã dùng."""
    from scripts.eval_chat import sample_ids
    tmp = sqlite3.connect(":memory:")
    tmp.execute("CREATE TABLE exercise(id INTEGER, kc TEXT)")
    tmp.executemany("INSERT INTO exercise VALUES (?, ?)", [
        (r[0], r[1]) for r in con.execute("SELECT id, kc FROM exercise WHERE owner_user_id IS NULL ORDER BY id")
        if r[0] not in exclude])
    return sample_ids(tmp, n, random.Random(f"{seed}:explain"))


# --- lỗi trong bài viết (P2) -------------------------------------------------------------------
def all_dev_essays() -> dict[str, dict]:
    from scripts.check_error_highlights import load_dev
    return {d["id"]: d for d in load_dev(10 ** 6, 0)}


def essay_item(p: dict, ctx: dict) -> dict:
    return {"id": f"{p['essay_id']}#{p['index']}", "kc": p["kc"],
            "hash": digest(ctx["sentence"], ctx["orig"], ctx["correction"])}


def build_sets() -> int:
    from scripts.check_error_highlights import _gold_diag, load_dev
    from scripts.eval_essay_explain import select_edits
    from src.chat.context import edit_context
    from src.bkt.store import load_exercise
    from src.config import db_path, load_kcs

    if SETS.exists() and (yaml.safe_load(SETS.read_text(encoding="utf-8")) or {}).get("confirmed"):
        print(f"{SETS.relative_to(ROOT)} đã chốt (confirmed: true) — không soạn lại.")
        return 1
    kcs = {k["code"]: k for k in load_kcs()}
    con = sqlite3.connect(f"file:{db_path()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row

    old_ex_ids = [int(r["exercise_id"]) for r in _read_csv(OLD_EXERCISE)]
    new_ex_ids = sample_exercises(con, N, NEW_SEED, set(old_ex_ids))
    old_ex = [load_exercise(con, i) for i in old_ex_ids]
    new_ex = [load_exercise(con, i) for i in new_ex_ids]

    old_essay_ids = [r["id"] for r in _read_csv(OLD_ESSAY)]
    used = {i.split("#")[0] for i in old_essay_ids}
    dev = all_dev_essays()
    diag = {}

    def edits_of(eid):
        if eid not in diag:
            diag[eid] = _gold_diag(dev[eid]["text"], dev[eid]["gold"])["edits"]
        return diag[eid]

    old_es = []
    for item_id in old_essay_ids:
        eid, idx = item_id.split("#")
        e = edits_of(eid)[int(idx)]
        old_es.append(({"essay_id": eid, "index": int(idx), "kc": e["kc"]}, edit_context(dev[eid]["text"], e, kcs)))
    pool = [{"id": d["id"], "text": d["text"], "edits": edits_of(d["id"])}
            for d in load_dev(N_ESSAYS, NEW_SEED) if d["id"] not in used]
    new_es = [(p, edit_context(p["text"], p["edit"], kcs)) for p in select_edits(pool, N, NEW_SEED)]

    data = {
        "confirmed": False,
        "note": ("Bộ đánh giá MR7. Chỉ id + mã băm (không chứa câu chữ W&I/FCE). Bộ mới seed 1, loại mục của bộ cũ; "
                 "chốt (confirmed: true) trước khi chạy, sau đó không sửa prompt theo từng câu của bộ mới."),
        "exercise": {"source_db": "data/app.db", "old": [exercise_item(x) for x in old_ex],
                     "new": [exercise_item(x) for x in new_ex]},
        "essay": {"source": f"W&I dev, chỉnh sửa vàng, ERRANT như ứng dụng; bộ mới: {N_ESSAYS} bài seed {NEW_SEED}",
                  "old": [essay_item(p, c) for p, c in old_es], "new": [essay_item(p, c) for p, c in new_es]},
    }
    SETS.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120), encoding="utf-8")
    LOCAL.mkdir(parents=True, exist_ok=True)
    (LOCAL / "new_sets_review.md").write_text(review_md(new_ex, new_es, kcs), encoding="utf-8")
    for name, items in (("bài tập cũ", old_ex), ("bài tập mới", new_ex)):
        print(f"{name}: {len(items)} — {dict(sorted(Counter(x['kc'] for x in items).items(), key=lambda t: int(t[0][1:])))}"
              f" — dạng {dict(Counter(x['type'] for x in items))}")
    for name, items in (("lỗi bài viết cũ", old_es), ("lỗi bài viết mới", new_es)):
        print(f"{name}: {len(items)} — {dict(sorted(Counter(p['kc'] for p, _ in items).items(), key=lambda t: int(t[0][1:])))}")
    print(f"→ {SETS.relative_to(ROOT)}; duyệt nội dung bộ mới: {(LOCAL / 'new_sets_review.md').relative_to(ROOT)}")
    return 0


def review_md(new_ex: list[dict], new_es: list[tuple[dict, dict]], kcs: dict) -> str:
    from src.bank.answers import wrong_answer
    from src.chat.context import format_answer, format_key
    out = ["# MR7 — hai bộ đánh giá mới (để duyệt, KHÔNG công bố: có câu chữ W&I/FCE)", "",
           f"## Bộ bài tập mới ({len(new_ex)} bài; người học giả trả lời sai như MR6)", ""]
    for i, ex in enumerate(new_ex, 1):
        out.append(f"**E{i}. {ex['kc']} {kcs[ex['kc']]['name']} — {ex['type']}** (id {ex['id']})")
        out.append(f"- Đề: {ex['prompt']}")
        if ex.get("options") and ex["type"] != "order":
            out += [f"  - {o}" for o in ex["options"]]
        ans = format_answer(ex, wrong_answer(ex)).replace("\n", " / ")
        out += [f"- Người học trả lời: {ans}", f"- Đáp án: {format_key(ex).replace(chr(10), ' / ')}", ""]
    out += [f"## Bộ lỗi bài viết mới ({len(new_es)} lỗi)", ""]
    for i, (p, c) in enumerate(new_es, 1):
        out.append(f"**W{i}. {p['kc']} {kcs[p['kc']]['name']}** ({p['essay_id']}#{p['index']}, {p['edit']['type']})")
        out += [f"- Câu: {c['sentence']}", f"- Sửa: '{c['orig'] or '∅'}' → '{c['correction'] or '∅'}'", ""]
    return "\n".join(out)


# --- chạy các bước ------------------------------------------------------------------------------
RUNS = LOCAL / "runs"
GRADE = LOCAL / "grade.csv"
GRADE_KEY = LOCAL / "grade_key.json"
SUMMARY = ROOT / "data" / "processed" / "mr7_eval" / "summary.json"
GRADE_FIELDS = ["code", "part", "kc", "context", "explanation", "correct", "note"]


def load_sets() -> dict:
    data = yaml.safe_load(SETS.read_text(encoding="utf-8"))
    if not data.get("confirmed"):
        raise SystemExit(f"{SETS.relative_to(ROOT)} chưa chốt (confirmed: true)")
    return data


def load_items(data: dict) -> list[dict]:
    """Mọi mục của 4 bộ, kèm ngữ cảnh giải thích dựng như ứng dụng; dừng nếu nội dung đổi so với mã băm đã chốt."""
    from scripts.check_error_highlights import _gold_diag
    from src.bank.answers import wrong_answer
    from src.bkt.store import load_exercise
    from src.chat.context import edit_context, exercise_context, format_answer, format_key
    from src.config import db_path, load_kcs

    kcs = {k["code"]: k for k in load_kcs()}
    con = sqlite3.connect(f"file:{db_path()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    items, bad = [], []
    for set_name in ("old", "new"):
        for it in data["exercise"][set_name]:
            ex = load_exercise(con, it["id"])
            if exercise_item(ex)["hash"] != it["hash"]:
                bad.append(f"bài tập {it['id']}")
            ans = wrong_answer(ex)
            lines = [f"[{ex['type']}] Đề: {ex['prompt']}"]
            if ex.get("options") and ex["type"] != "order":
                lines += [f"  · {o}" for o in ex["options"]]
            lines += [f"Người học trả lời: {format_answer(ex, ans)}", f"Đáp án: {format_key(ex)}"]
            items.append({"part": "exercise", "set": set_name, "id": str(it["id"]), "kc": it["kc"],
                          "flags": it.get("flags", []), "ctx": exercise_context(ex, answer=ans, correct=False),
                          "display": "\n".join(lines)})
    dev = all_dev_essays()
    diag: dict[str, list] = {}
    for set_name in ("old", "new"):
        for it in data["essay"][set_name]:
            eid, idx = it["id"].split("#")
            if eid not in diag:
                diag[eid] = _gold_diag(dev[eid]["text"], dev[eid]["gold"])["edits"]
            e = diag[eid][int(idx)]
            ctx = edit_context(dev[eid]["text"], e, kcs)
            if digest(ctx["sentence"], ctx["orig"], ctx["correction"]) != it["hash"]:
                bad.append(f"lỗi bài viết {it['id']}")
            items.append({"part": "essay", "set": set_name, "id": it["id"], "kc": it["kc"],
                          "flags": it.get("flags", []), "ctx": ctx,
                          "display": f"Câu: {ctx['sentence']}\nSửa: '{ctx['orig'] or '∅'}' → '{ctx['correction'] or '∅'}'"})
    if bad:
        raise SystemExit("Nội dung đổi so với bộ đã chốt: " + ", ".join(bad))
    return items


def _key(it: dict) -> str:
    return f"{it['part']}/{it['set']}/{it['id']}"


def run(steps: list[int]) -> int:
    from src.chat.bot import LLM_LABEL, ChatBot
    from src.config import load_env, load_settings
    from src.diagnosis.service import serve_from_config, serve_health_problem
    load_env()
    cfg = load_settings()
    serve = serve_from_config(cfg)
    if serve is None:
        raise SystemExit("Cần máy phục vụ (TLCN_SERVE_URL)")
    problem = serve_health_problem(serve, need=("qwen",))
    if problem:
        raise SystemExit(problem)
    items = load_items(load_sets())
    RUNS.mkdir(parents=True, exist_ok=True)
    for step in steps:
        path = RUNS / f"step{step}.jsonl"
        done = {}
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                r = json.loads(line)
                if r["source"] == "llm":
                    done[r["key"]] = r
        bot = ChatBot(serve.chat, {**cfg, "chat": {**cfg["chat"], "explain_version": step}})
        todo = [it for it in items if _key(it) not in done]
        print(f"Bước {step}: {len(done)} đã có, còn {len(todo)}", flush=True)
        with open(path, "a", encoding="utf-8") as f:
            for i, it in enumerate(todo, 1):
                fn = bot.explain if it["part"] == "exercise" else bot.explain_essay
                text, src = fn(it["ctx"])
                if src != "llm":                                   # thử lại một lần khi máy phục vụ lỗi
                    text, src = fn(it["ctx"])
                llm = text.split(LLM_LABEL, 1)[1].strip() if src == "llm" else ""
                f.write(json.dumps({"key": _key(it), "step": step, "source": src, "text": llm,
                                    "error": bot.last_error or ""}, ensure_ascii=False) + "\n")
                f.flush()
                print(f"  bước {step} {i}/{len(todo)} {_key(it)} [{src}]", flush=True)
    return 0


def _runs(step: int) -> dict[str, dict]:
    out = {}
    path = RUNS / f"step{step}.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
        r = json.loads(line)
        if r["source"] == "llm" or r["key"] not in out:
            out[r["key"]] = r
    return out


def make_grading(steps: list[int], seed: int = 0, anchor: int = 0) -> int:
    """Một file chấm cho các bước: hàng xáo trộn (seed cố định), mã G001…; khóa (mã → bước, bộ, mục) để riêng.
    Mục đã có trong grade.csv giữ nguyên điểm; chỉ thêm mục mới. `anchor` > 0: trộn thêm vào đợt mới chừng ấy mục
    ĐÃ chấm (chép lại lời giải thích, mã mới, cờ "anchor" trong khóa) để đợt mới không chỉ toàn một bước và để đo độ
    ổn định của người chấm; hàng neo không tính vào tỉ lệ."""
    items = {_key(it): it for it in load_items(load_sets())}
    old_rows, key = [], {}
    if GRADE.exists():
        old_rows = _read_csv(GRADE)
        key = json.loads(GRADE_KEY.read_text(encoding="utf-8"))
    have = {(v["step"], v["key"]) for v in key.values()}
    new = [(s, k, r) for s in steps for k, r in _runs(s).items() if (s, k) not in have and k in items]
    rng = random.Random(f"{seed}:{len(key)}")
    batch = [(s, k, r, False) for s, k, r in new]
    if anchor and new:
        anchored = {(v["step"], v["key"]) for v in key.values() if v.get("anchor")}
        graded = sorted({(v["step"], v["key"]) for v in key.values() if not v.get("anchor") and v["source"] == "llm"
                         and (v["step"], v["key"]) not in anchored and v["step"] not in steps})
        picks = rng.sample(graded, min(anchor, len(graded)))
        batch += [(s, k, _runs(s)[k], True) for s, k in picks]
    rng.shuffle(batch)
    rows = list(old_rows)
    for s, k, r, is_anchor in batch:
        code = f"G{len(key) + 1:03d}"
        it = items[k]
        key[code] = {"step": s, "key": k, "source": r["source"], **({"anchor": True} if is_anchor else {})}
        rows.append({"code": code, "part": "bài tập" if it["part"] == "exercise" else "bài viết", "kc": it["kc"],
                     "context": it["display"], "explanation": r["text"] or "(máy phục vụ lỗi — không chấm)",
                     "correct": "", "note": ""})
    LOCAL.mkdir(parents=True, exist_ok=True)
    with open(GRADE, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=GRADE_FIELDS)
        w.writeheader()
        w.writerows(rows)
    GRADE_KEY.write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(batch)} hàng mới ({len(batch) - len(new)} neo), tổng {len(rows)} → {GRADE.relative_to(ROOT)} (chấm cột correct = 1/0)")
    return 0


def summarize_grades(rows: list[dict], key: dict, flags: dict[str, list]) -> dict:
    """Tỉ lệ đúng theo bước × phần × bộ, cả khi có và khi bỏ mục gắn cờ, kèm theo KC."""
    from collections import defaultdict
    cell = defaultdict(lambda: {"n": 0, "ok": 0, "n_clean": 0, "ok_clean": 0, "failed": 0,
                                "by_kc": defaultdict(lambda: [0, 0])})
    for r in rows:
        k = key[r["code"]]
        if k.get("anchor"):
            continue
        part, set_name, _ = k["key"].split("/", 2)
        c = cell[f"step{k['step']}/{part}/{set_name}"]
        if k["source"] != "llm":
            c["failed"] += 1
            continue
        g = (r.get("correct") or "").strip()
        if g not in ("0", "1"):
            continue
        c["n"] += 1
        c["ok"] += int(g)
        c["by_kc"][r["kc"]][0] += int(g)
        c["by_kc"][r["kc"]][1] += 1
        if not flags.get(k["key"]):
            c["n_clean"] += 1
            c["ok_clean"] += int(g)
    out = {}
    for name, c in sorted(cell.items()):
        out[name] = {"n": c["n"], "correct": c["ok"], "rate": round(c["ok"] / c["n"], 3) if c["n"] else None,
                     "n_unflagged": c["n_clean"], "correct_unflagged": c["ok_clean"],
                     "rate_unflagged": round(c["ok_clean"] / c["n_clean"], 3) if c["n_clean"] else None,
                     "llm_failed": c["failed"],
                     "by_kc": {kc: f"{a}/{b}" for kc, (a, b) in sorted(c["by_kc"].items(), key=lambda t: int(t[0][1:]))}}
    return out


def anchor_agreement(rows: list[dict], key: dict) -> dict:
    """Hàng neo (mục chấm lại) so với lần chấm đầu của cùng bước + mục."""
    first = {(key[r["code"]]["step"], key[r["code"]]["key"]): (r.get("correct") or "").strip()
             for r in rows if not key[r["code"]].get("anchor")}
    n, same, diff = 0, 0, []
    for r in rows:
        k = key[r["code"]]
        g = (r.get("correct") or "").strip()
        if not k.get("anchor") or g not in ("0", "1"):
            continue
        n += 1
        if first.get((k["step"], k["key"])) == g:
            same += 1
        else:
            diff.append(r["code"])
    return {"n": n, "same": same, "diff": diff}


def summarize() -> int:
    data = load_sets()
    flags = {f"{part}/{s}/{it['id']}": it.get("flags", []) for part in ("exercise", "essay")
             for s in ("old", "new") for it in data[part][s]}
    rows, key = _read_csv(GRADE), json.loads(GRADE_KEY.read_text(encoding="utf-8"))
    res = summarize_grades(rows, key, flags)
    agree = anchor_agreement(rows, key)
    if agree["n"]:
        res["anchor_agreement"] = agree
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    for name, v in res.items():
        if name == "anchor_agreement":
            print(f"Hàng neo chấm lại khớp lần đầu: {v['same']}/{v['n']} (khác: {', '.join(v['diff']) or '—'})")
            continue
        print(f"{name:28s} {v['correct']}/{v['n']} = {v['rate']}   bỏ mục có cờ: {v['correct_unflagged']}/"
              f"{v['n_unflagged']} = {v['rate_unflagged']}" + (f"   (Qwen lỗi {v['llm_failed']})" if v["llm_failed"] else ""))
    print(f"→ {SUMMARY.relative_to(ROOT)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build-sets", action="store_true", help="bước 0: chọn bộ mới, ghi danh sách id")
    ap.add_argument("--run", action="store_true", help="sinh lời giải thích cho các bước (cần máy phục vụ)")
    ap.add_argument("--grading", action="store_true", help="dựng file chấm mù cho các bước")
    ap.add_argument("--summarize", action="store_true")
    ap.add_argument("--steps", type=int, nargs="+", default=[0, 1])
    ap.add_argument("--anchor", type=int, default=0, help="--grading: trộn thêm N mục đã chấm của bước khác để chấm lại")
    a = ap.parse_args(argv)
    if a.build_sets:
        return build_sets()
    if a.run:
        return run(a.steps)
    if a.grading:
        return make_grading(a.steps, anchor=a.anchor)
    if a.summarize:
        return summarize()
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
