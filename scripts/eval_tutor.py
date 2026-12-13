"""Đánh giá trợ lý đa lượt trên 20 kịch bản soạn trước (data/curated/tutor_eval_scenarios.yaml).

    python scripts/eval_tutor.py --confirmed [--db bản_sao.db] [--serve]   # chạy, ghi .local/tutor_eval/tutor.csv
    python scripts/eval_tutor.py --summarize                                # sau khi chấm tay cột correct

--confirmed: người dùng đã chốt bộ kịch bản (không sửa kịch bản sau khi đã đo). --db: DB đã chạy build_kb.py (kho tri
thức làm căn cứ). --serve: dùng Qwen trên máy phục vụ; không có thì chạy với câu trả lời mẫu (vẫn chấm được phần tất
định). Tự chấm: tham chiếu đúng lỗi, đúng ý định (nếu kịch bản ghi), có nguồn chứa KC/từ kỳ vọng (câu kiến thức).
Cột correct (1/0) người dùng chấm tay: câu trả lời đúng.
"""
import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SCENARIOS = ROOT / "data" / "curated" / "tutor_eval_scenarios.yaml"
OUT_CSV = ROOT / ".local" / "tutor_eval" / "tutor.csv"
FIELDS = ["id", "group", "turns", "intent", "ref", "sources", "text", "source", "ref_ok", "intent_ok", "sources_ok",
          "auto_ok", "correct", "note"]


def load_scenarios(path: Path = SCENARIOS) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def _find(text: str, s: str, k: int) -> int:
    """Lần xuất hiện thứ k của s theo nguyên từ (ranh giới chỉ ở đầu/cuối là chữ) — cùng quy ước với kịch bản."""
    left = r"(?<!\w)" if re.match(r"\w", s) else ""
    right = r"(?!\w)" if re.search(r"\w$", s) else ""
    ms = list(re.finditer(left + re.escape(s) + right, text))
    if len(ms) < k:
        raise ValueError(f"Không tìm thấy lần {k} của “{s}” trong bài")
    return ms[k - 1].start()


def essay_objects(data: dict, kcs: dict) -> list:
    from src.chat.refs import edit_objects
    text = data["essay"]["text"]
    edits = []
    for e in data["essay"]["edits"]:
        i = _find(text, e["orig"], e["occurrence"])
        edits.append({**e, "char_start": i, "char_end": i + len(e["orig"])})
    return edit_objects(text, edits, kcs)


def run_scenario(sc: dict, objects: list, con, index_all, bot, settings: dict, rules: dict) -> dict:
    from src.chat.tutor import respond
    history, focus, reply = [], sc.get("focus_index"), None
    out_of_range = False
    for q in sc["turns"]:
        reply = respond(q, mode="essay", user_id="eval", context_text="Bài viết của người học (đánh giá).",
                        objects=objects, focus=focus, history=history, summary=None, answer_keys=[], con=con,
                        index_all=index_all, bot=bot, settings=settings, rules=rules)
        history += [{"role": "user", "text": q}, {"role": "assistant", "text": reply.text}]
        focus = reply.focus
        out_of_range = bool(reply.meta.get("out_of_range"))
    refs = reply.meta.get("refs") or {}
    return {"id": sc["id"], "group": sc["group"], "turns": " | ".join(sc["turns"]), "intent": reply.meta.get("intent"),
            "ref": refs.get("n"), "out_of_range": out_of_range, "sources": reply.meta.get("sources") or [],
            "text": reply.text, "source": reply.source}


def score(sc: dict, out: dict) -> dict:
    ref_ok = intent_ok = sources_ok = None
    if sc["group"] == "error_ref":
        ref_ok = bool(out["out_of_range"]) if sc.get("expect_out_of_range") else out["ref"] == sc["expect_ref"]
    else:
        got = {s.get("kc") for s in out["sources"]} | {f"vocab:{s['word']}" for s in out["sources"] if s.get("word")}
        sources_ok = any(x in got for x in sc["expect_sources"])
    if sc.get("expect_intent"):
        intent_ok = out["intent"] == sc["expect_intent"]
    checks = [x for x in (ref_ok, intent_ok, sources_ok) if x is not None]
    return {"ref_ok": ref_ok, "intent_ok": intent_ok, "sources_ok": sources_ok, "auto_ok": all(checks)}


def summarize(path: Path) -> dict:
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    by = defaultdict(lambda: {"n": 0, "auto_ok": 0, "graded": 0, "correct": 0})
    for r in rows:
        g = by[r["group"]]
        g["n"] += 1
        g["auto_ok"] += r["auto_ok"] == "True"
        if r["correct"].strip() in ("0", "1"):
            g["graded"] += 1
            g["correct"] += r["correct"].strip() == "1"
    return dict(by)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--confirmed", action="store_true", help="người dùng đã chốt bộ kịch bản")
    ap.add_argument("--db", help="DB đã chạy build_kb.py (mặc định DB của ứng dụng)")
    ap.add_argument("--serve", action="store_true", help="dùng Qwen trên máy phục vụ")
    ap.add_argument("--summarize", action="store_true", help="tổng hợp file đã chấm tay")
    args = ap.parse_args(argv)
    if args.summarize:
        if not OUT_CSV.exists():
            print(f"Chưa có {OUT_CSV.relative_to(ROOT)}.")
            return 1
        res = summarize(OUT_CSV)
        for g, v in res.items():
            print(f"{g}: tự chấm đạt {v['auto_ok']}/{v['n']}; đúng {v['correct']}/{v['graded']} câu đã chấm tay")
        return 0
    if not args.confirmed:
        print("Chỉ chạy sau khi người dùng đã chốt data/curated/tutor_eval_scenarios.yaml (thêm --confirmed).")
        return 2
    from src import config
    from src.chat.bot import ChatBot
    from src.chat.intent import load_rules
    from src.db import connect
    from src.kb.search import build_index
    config.load_env()
    settings = config.load_settings()
    llm = None
    if args.serve:
        from src.diagnosis.service import serve_from_config
        serve = serve_from_config(settings)
        if serve is None:
            print("Cần máy phục vụ: bật notebooks/model_serve.ipynb và đặt TLCN_SERVE_URL.")
            return 1
        llm = serve.chat
    db = Path(args.db) if args.db else config.db_path()
    con = connect(db)
    index_all = build_index(con, settings, include_unreviewed=True)
    if not index_all.n:
        print("Kho tri thức rỗng: chạy python scripts/build_kb.py trước.")
        return 1
    data = load_scenarios()
    objects = essay_objects(data, {k["code"]: k for k in config.load_kcs()})
    bot, rules = ChatBot(llm=llm, cfg=settings["chat"]), load_rules()
    rows = []
    for sc in data["scenarios"]:
        out = run_scenario(sc, objects, con, index_all, bot, settings, rules)
        rows.append({**out, **score(sc, out), "sources": "; ".join(s["label"] for s in out["sources"]),
                     "correct": "", "note": ""})
        print(f"  {sc['id']}: {'đạt' if rows[-1]['auto_ok'] else 'TRƯỢT'} (ý định {out['intent']}, lỗi {out['ref']})")
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    summary = {g: {"n": sum(r["group"] == g for r in rows), "auto_ok": sum(r["group"] == g and r["auto_ok"] for r in rows)}
               for g in ("error_ref", "knowledge")}
    summary.update({"llm": bool(llm), "db": str(db)})
    dest = ROOT / "data" / "processed" / "tutor_eval" / "summary.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Tự chấm: {summary}. Chấm tay cột correct trong {OUT_CSV.relative_to(ROOT)}, rồi chạy --summarize.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
