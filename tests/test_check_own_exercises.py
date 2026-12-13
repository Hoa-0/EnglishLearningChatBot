"""Script lấy mẫu bài từ lỗi cá nhân để kiểm tay (không đọc data/raw trong test)."""
import csv
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _load():
    spec = importlib.util.spec_from_file_location("check_own_exercises", ROOT / "scripts" / "check_own_exercises.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _essay(i):
    text = f"We visited the old museum on monday with friends {i}. She go to the big school with me every day."
    a, b = text.index("monday"), text.index("go ")
    return {"id": f"e{i}", "text": text, "diag": {"edits": [
        {"sentence": 0, "type": "R:ORTH", "orig": "monday", "correction": "Monday", "kc": "K2",
         "char_start": a, "char_end": a + 6},
        {"sentence": 1, "type": "R:VERB:SVA", "orig": "go", "correction": "goes", "kc": "K4",
         "char_start": b, "char_end": b + 2}]}}


def test_sample_from_fake_essays(tmp_path):
    mod = _load()
    rows = mod.sample([_essay(1), _essay(2)], {"K2": 0.9, "K4": 0.9}, 0.5, {"min_words": 8, "max_words": 30},
                      n_sample=50, seed=0)
    assert {r["essay"] for r in rows} == {"e1", "e2"}
    assert sorted(r["type"] for r in rows if r["essay"] == "e1") == ["choose", "choose", "fix", "fix"]   # chấm phân biệt hoa thường
    out = tmp_path / "s.csv"
    mod.write_csv(rows, out)
    with open(out, encoding="utf-8-sig") as f:
        got = list(csv.DictReader(f))
    assert list(got[0].keys()) == ["essay", "kc", "type", "prompt", "options", "answer", "valid", "note"]
    assert all(g["valid"] == "" for g in got)


def test_summarize_rate(tmp_path):
    mod = _load()
    out = tmp_path / "s.csv"
    rows = [{"essay": "e", "kc": k, "type": "fix", "prompt": "p", "options": "", "answer": "a"} for k in ("K2", "K4", "K4")]
    mod.write_csv(rows, out)
    text = out.read_text(encoding="utf-8-sig").splitlines()
    text = [text[0]] + [line.replace(",a,,", ",a,1,") for line in text[1:3]] + [text[3].replace(",a,,", ",a,0,")]
    out.write_text("\n".join(text) + "\n", encoding="utf-8-sig")
    s = mod.summarize(out)
    assert s["n"] == 3 and s["valid"] == 2 and abs(s["rate"] - 2 / 3) < 1e-9 and s["by_kc"]["K4"] == {"n": 2, "valid": 1}
