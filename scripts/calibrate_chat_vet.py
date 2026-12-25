"""Hiệu chỉnh bộ kiểm tra lời Qwen (src/chat/vet.py) trên các lời giải thích lỗi đã chấm tay của lần thử nâng độ đúng
lời giải thích (.local/mr7_eval/grade.csv: 520 lời, cột correct 1/0) — dữ liệu tách biệt với bộ đánh giá phản hồi.

    python scripts/calibrate_chat_vet.py            # in bảng, ghi data/processed/chat_vet/calibration.json (chỉ số đếm)

Với mỗi lời: chạy vet() với chữ bị sửa (bài viết: dòng "Sửa: 'a' → 'b'"; bài tập: khác biệt đầu tiên giữa câu trả lời
và đáp án) và nội dung đã kiểm của KC. Báo: lời đúng còn giữ bao nhiêu, lời sai bị chặn bao nhiêu, tỉ lệ đúng trong các
lời giữ lại, lý do chặn. Bộ này chỉ để chọn cấu hình; số đo chính là lần chấm phản hồi sau khi sửa.
"""
import argparse
import csv
import difflib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.chat.vet import load_vet_rules, verified_text, vet  # noqa: E402

GRADE = ROOT / ".local" / "mr7_eval" / "grade.csv"
OUT = ROOT / "data" / "processed" / "chat_vet" / "calibration.json"


def edit_of(row: dict) -> tuple[str, str]:
    ctx = row["context"]
    m = re.search(r"^Sửa: '(.*)' → '(.*)'\s*$", ctx, re.M)
    if m:
        return m.group(1), m.group(2)
    ans = re.search(r"^Người học trả lời: (.*)$", ctx, re.M)
    key = re.search(r"^Đáp án: (.*)$", ctx, re.M)
    if not (ans and key):
        return "", ""
    a, b = ans.group(1).split(), key.group(1).split()
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op != "equal":
            return " ".join(a[i1:i2]).strip(".,!?"), " ".join(b[j1:j2]).strip(".,!?")
    return "", ""


def calibrate(rows: list[dict], rules: dict) -> dict:
    out = {}
    for part in ("bài viết", "bài tập", "tất cả"):
        sel = [r for r in rows if part == "tất cả" or r["part"] == part]
        res = Counter()
        reasons = Counter()
        for r in sel:
            o, c = edit_of(r)
            kept, why = vet(r["explanation"], o, c, verified_text(r["kc"]), rules)
            ok = r["correct"] == "1"
            res[("giữ" if kept else "chặn", "đúng" if ok else "sai")] += 1
            for w in why:
                reasons[w.split(":")[0] + (":" + w.split(":", 1)[1] if w.startswith("term") else "")] += 1
        n_ok, n_bad = res[("giữ", "đúng")] + res[("chặn", "đúng")], res[("giữ", "sai")] + res[("chặn", "sai")]
        kept = res[("giữ", "đúng")] + res[("giữ", "sai")]
        out[part] = {"n": len(sel), "correct": n_ok, "wrong": n_bad,
                     "correct_kept": res[("giữ", "đúng")], "wrong_blocked": res[("chặn", "sai")],
                     "accuracy_before": round(n_ok / len(sel), 3) if sel else None,
                     "accuracy_kept": round(res[("giữ", "đúng")] / kept, 3) if kept else None,
                     "kept_share": round(kept / len(sel), 3) if sel else None,
                     "reasons": dict(reasons.most_common())}
    return out


def main(argv=None) -> int:
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args(argv)
    if not GRADE.exists():
        print(f"Không có {GRADE.relative_to(ROOT)} (dữ liệu chấm tay cục bộ).")
        return 1
    rows = list(csv.DictReader(open(GRADE, encoding="utf-8-sig")))
    res = calibrate(rows, load_vet_rules())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for part, v in res.items():
        print(f"{part}: {v['n']} lời, đúng {v['correct']} → giữ {v['correct_kept']}; sai {v['wrong']} → chặn "
              f"{v['wrong_blocked']}; tỉ lệ đúng {v['accuracy_before']} → {v['accuracy_kept']} trên {v['kept_share']:.0%} "
              f"số lời giữ lại")
        print("   lý do:", v["reasons"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
