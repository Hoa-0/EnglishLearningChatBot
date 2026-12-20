"""Đánh giá thực hành hội thoại đóng vai trên 10 kịch bản soạn trước (data/curated/practice_eval_scenarios.yaml).

    python scripts/eval_roleplay.py --confirmed --serve [--db bản_sao.db]   # chạy, ghi .local/roleplay_eval/roleplay.csv
    python scripts/eval_roleplay.py --summarize                              # sau khi chấm tay các cột in_role...

--confirmed: người dùng đã chốt bộ kịch bản (không sửa sau khi đã đo). Cần máy phục vụ: Qwen + LoRA tìm lỗi, Qwen
gốc đóng vai. Chạy trên bản sao DB (ghi phiên, sổ lỗi của người dùng "eval-roleplay").
Tự chấm: errors_found (lỗi cài sẵn được phát hiện ở đúng lượt, chồng lên đúng chỗ, đúng KC), extra_errors (lỗi
ghi thêm), summary_kcs (tóm tắt có đủ KC cài sẵn), no_mastery (mastery không đổi). Chấm tay (1/0): in_role, level,
no_inline_fix, side_answer (chỉ kịch bản có câu hỏi phụ).
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SCENARIOS = ROOT / "data" / "curated" / "practice_eval_scenarios.yaml"
OUT_CSV = ROOT / ".local" / "roleplay_eval" / "roleplay.csv"
USER = "eval-roleplay"
MANUAL = ["in_role", "level", "no_inline_fix", "side_answer"]
FIELDS = ["id", "situation", "cefr", "transcript", "planted", "found", "missed", "extra", "extra_errors",
          "summary_kcs", "no_mastery", *MANUAL, "note"]


def load_scenarios(path: Path = SCENARIOS) -> list[dict]:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))["scenarios"]


def planted_span(text: str, e: dict) -> tuple[int, int]:
    """Vị trí lần xuất hiện thứ `occurrence` của orig (theo nguyên từ) — cùng quy ước với kịch bản."""
    left = r"(?<!\w)" if re.match(r"\w", e["orig"]) else ""
    right = r"(?!\w)" if re.search(r"\w$", e["orig"]) else ""
    m = list(re.finditer(left + re.escape(e["orig"]) + right, text))[e["occurrence"] - 1]
    return m.start(), m.end()


def match_errors(text: str, planted: list[dict], detected: list[dict]) -> tuple[list, list, list]:
    """(lỗi cài sẵn tìm thấy, bỏ sót, lỗi ghi thêm). Tìm thấy: một lỗi phát hiện cùng KC có đoạn chồng lên (hoặc chạm
    vào, với chỉnh sửa chèn) đoạn của lỗi cài sẵn. Mỗi lỗi phát hiện chỉ khớp một lỗi cài sẵn."""
    used, found, missed = set(), [], []
    for e in planted:
        a, b = planted_span(text, e)
        hit = next((i for i, d in enumerate(detected) if i not in used and d["kc"] == e["kc"]
                    and d.get("char_start") is not None and d["char_start"] <= b and a <= d["char_end"]), None)
        if hit is None:
            missed.append(e)
        else:
            used.add(hit)
            found.append(e)
    extra = [d for i, d in enumerate(detected) if i not in used]
    return found, missed, extra


def score(scenario: dict, turns: list[dict], summary: dict, mastery_same: bool) -> dict:
    """turns: lượt người học không phải câu hỏi phụ, theo thứ tự kịch bản, kèm errors đã ghi."""
    learner = [t for t in scenario["turns"] if not t.get("side_question")]
    planted = found = missed = extra = 0
    miss_txt, extra_txt = [], []
    for spec, got in zip(learner, turns):
        f, m, x = match_errors(spec["text"], spec["errors"], got["errors"])
        planted += len(spec["errors"])
        found += len(f)
        missed += len(m)
        extra += len(x)
        miss_txt += [f"{e['orig']}→{e['correction']} ({e['kc']})" for e in m]
        extra_txt += [f"{d['orig']}→{d['correction']} ({d['kc']})" for d in x]
    want = {e["kc"] for t in learner for e in t["errors"]}
    got_kcs = {e["kc"] for e in summary["errors"]}
    return {"planted": planted, "found": found, "missed": "; ".join(miss_txt), "extra": "; ".join(extra_txt),
            "extra_errors": extra, "summary_kcs": want <= got_kcs, "no_mastery": mastery_same}


def transcript(s: dict) -> str:
    out = []
    for t in s["turns"]:
        who = {"bot": "BOT", "side": "PHỤ", "user": "NGƯỜI HỌC" + (" (hỏi phụ)" if t["side"] else "")}[t["role"]]
        line = f"{who}: {t['text']}"
        if t["errors"]:
            line += "  [lỗi: " + "; ".join(f"{e['orig']}→{e['correction']} {e['kc']}" for e in t["errors"]) + "]"
        out.append(line)
    return "\n".join(out)


def summarize(path: Path) -> dict:
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    res = {"n": len(rows), "planted": sum(int(r["planted"]) for r in rows), "found": sum(int(r["found"]) for r in rows),
           "extra_errors": sum(int(r["extra_errors"]) for r in rows),
           "summary_kcs_ok": sum(r["summary_kcs"] == "True" for r in rows),
           "no_mastery_ok": sum(r["no_mastery"] == "True" for r in rows)}
    res["recall"] = res["found"] / res["planted"] if res["planted"] else None
    for col in MANUAL:
        graded = [r[col].strip() for r in rows if r[col].strip() in ("0", "1")]
        res[col] = {"graded": len(graded), "ok": graded.count("1")}
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--confirmed", action="store_true", help="người dùng đã chốt bộ kịch bản")
    ap.add_argument("--serve", action="store_true", help="dùng máy phục vụ (bắt buộc khi chạy)")
    ap.add_argument("--db", help="bản sao DB (mặc định DB của ứng dụng — nên dùng bản sao)")
    ap.add_argument("--summarize", action="store_true", help="tổng hợp file đã chấm tay")
    args = ap.parse_args(argv)
    if args.summarize:
        if not OUT_CSV.exists():
            print(f"Chưa có {OUT_CSV.relative_to(ROOT)}.")
            return 1
        res = summarize(OUT_CSV)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        dest = ROOT / "data" / "processed" / "roleplay_eval" / "summary.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0
    if not args.confirmed:
        print("Chỉ chạy sau khi người dùng đã chốt data/curated/practice_eval_scenarios.yaml (thêm --confirmed).")
        return 2
    if not args.serve:
        print("Thực hành hội thoại cần máy phục vụ: thêm --serve (bật notebooks/model_serve.ipynb, đặt TLCN_SERVE_URL).")
        return 2
    from server.routers.roleplay import _side_answerer, error_finder
    from src import config
    from src.bkt.store import get_mastery
    from src.chat import roleplay as rp
    from src.chat.bot import ChatBot
    from src.db import connect, create_schema
    from src.diagnosis.service import serve_from_config
    from src.kb.search import build_index
    config.load_env()
    settings = config.load_settings()
    serve = serve_from_config(settings)
    if serve is None:
        print("Chưa đặt TLCN_SERVE_URL.")
        return 1
    con = connect(Path(args.db) if args.db else config.db_path())
    create_schema(con)
    with con:                                    # mastery cố định để kiểm "không đổi mastery"
        con.executemany("INSERT OR REPLACE INTO mastery(user_id, kc, p) VALUES (?,?,0.4)",
                        [(USER, r[0]) for r in con.execute("SELECT code FROM kc")])
    situations = rp.load_situations(settings)
    bot = ChatBot(serve.chat, settings)
    side = _side_answerer(con, build_index(con, settings, include_unreviewed=True), bot, settings)
    finder = error_finder(serve)
    rows = []
    for sc in load_scenarios():
        before = get_mastery(con, USER)
        sid = rp.start(con, USER, sc["situation"], settings, situations)
        for t in sc["turns"]:
            for attempt in range(2):             # máy phục vụ qua tunnel đôi khi rớt: thử lại một lần
                try:
                    rp.take_turn(con, USER, sid, t["text"], find_errors=finder, llm=serve.chat, side_answer=side,
                                 settings=settings, situations=situations)
                    break
                except rp.RoleplayError as e:
                    if attempt:
                        raise SystemExit(f"{sc['id']}: {e}")
        summary = rp.end(con, USER, sid, situations)
        s = rp.get(con, USER, sid)
        learner = [t for t in s["turns"] if t["role"] == "user" and not t["side"]]
        res = score(sc, learner, summary, get_mastery(con, USER) == before)
        rows.append({"id": sc["id"], "situation": sc["situation"], "cefr": situations[sc["situation"]]["cefr"],
                     "transcript": transcript(s), **res, **{c: "" for c in MANUAL}, "note": ""})
        print(f"  {sc['id']}: tìm thấy {res['found']}/{res['planted']}, ghi thêm {res['extra_errors']}, "
              f"tóm tắt {'đủ' if res['summary_kcs'] else 'THIẾU'} KC, mastery {'không đổi' if res['no_mastery'] else 'ĐỔI'}")
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"Chấm tay các cột {', '.join(MANUAL)} (1/0; side_answer chỉ pr04, pr08) trong "
          f"{OUT_CSV.relative_to(ROOT)}, rồi chạy --summarize.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
