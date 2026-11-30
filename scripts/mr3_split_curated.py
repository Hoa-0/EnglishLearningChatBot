"""MR3 · Tách KC của các bài giáo trình chọn tay (data/curated/*.yaml) theo đồ thị 14 KC — chạy MỘT lần.

    python scripts/mr3_split_curated.py            # in phân loại, không ghi
    python scripts/mr3_split_curated.py --write    # ghi lại kc trong các file YAML (chỉ sửa dòng "- kc: ...")

K4 -> K13 (số ít/số nhiều): bài thuộc mục "Nouns" của Bissonnette hoặc đề "Plural of ...".
K8 -> K14 (cụm động từ): bài điền từ mà đáp án, khi điền vào chỗ trống, là tiểu từ của cụm động từ theo spaCy
(nhãn phụ thuộc "prt"); còn lại giữ K8 (giới từ, collocation).
"""
import argparse
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CURATED = ROOT / "data" / "curated"
_nlp = None


def is_particle(prompt: str, answer: str) -> bool:
    global _nlp
    if _nlp is None:
        import spacy
        _nlp = spacy.load("en_core_web_sm")
    text = re.sub(r"\[box:.*?\]|\(.*?\)\s*$", "", prompt).strip()
    if "___" not in text:
        return False
    before, after = text.split("___", 1)
    doc = _nlp(before + answer + after)
    start = len(before)
    for t in doc:
        if not (start <= t.idx < start + len(answer)):
            continue
        if t.dep_ == "prt":
            return True
        # tiểu từ spaCy gán advmod/prep nhưng đứng ngay sau động từ, không có tân ngữ giới từ riêng
        # (come back, look forward to, be up to, going on)
        if (t.lower_ in PARTICLES and t.head.pos_ in ("VERB", "AUX") and t.i == t.head.i + 1
                and t.dep_ in ("advmod", "prep") and not any(c.dep_ == "pobj" for c in t.children)):
            return True
    return False


# Soát tay (2026-12-06): cụm động từ spaCy không nhận ra
MANUAL_K14 = ("what you’ve been ___ to", "so much going ___")

PARTICLES = {"up", "out", "off", "down", "away", "back", "over", "around", "through", "along", "forward", "on",
             "in", "under"}


def classify(item: dict) -> str:
    kc = item["kc"]
    if kc == "K4":
        sec = str(item.get("source", {}).get("section", ""))
        return "K13" if "Nouns" in sec or str(item["prompt"]).startswith("Plural of") else "K4"
    if kc == "K8" and item.get("type") == "fill":
        if any(m in str(item["prompt"]) for m in MANUAL_K14):
            return "K14"
        ans = item["answer"][0] if isinstance(item["answer"], list) else str(item["answer"])
        return "K14" if is_particle(str(item["prompt"]), str(ans)) else "K8"
    return kc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    total = {}
    for path in sorted(CURATED.glob("*.yaml")):
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        starts = [i for i, l in enumerate(lines) if l.startswith("- kc: ")]
        changed = 0
        for n, i in enumerate(starts):
            old = lines[i][len("- kc: "):].strip()
            if old not in ("K4", "K8"):
                continue
            block = "".join(lines[i:starts[n + 1] if n + 1 < len(starts) else len(lines)])
            item = yaml.safe_load(block)[0]
            new = classify(item)
            total[(old, new)] = total.get((old, new), 0) + 1
            if new != old:
                print(f"  {path.name}: {old} -> {new} | {str(item['prompt'])[:90]} | {item['answer']}")
                lines[i] = f"- kc: {new}\n"
                changed += 1
        if a.write and changed:
            path.write_text("".join(lines), encoding="utf-8")
    print("Tổng:", {f"{o}->{n}": c for (o, n), c in sorted(total.items())},
          "(đã ghi)" if a.write else "(chưa ghi; thêm --write)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
