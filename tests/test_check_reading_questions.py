"""Lấy mẫu câu hỏi đọc hiểu đã qua kiểm tra để kiểm tay."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_reading_questions", ROOT / "scripts" / "check_reading_questions.py")
crq = importlib.util.module_from_spec(spec)
spec.loader.exec_module(crq)


def _file(tmp_path):
    rows = []
    for i in range(6):
        qs = [{"kind": "detail", "question": f"Q{i}-{j}?", "options": ["a", "b", "c", "d"], "answer": 2,
               "evidence": "e", "passed": j % 2 == 0} for j in range(4)]
        rows.append({"reading_id": f"r{i}", "cefr": "A2", "title": f"T{i}", "status": "ok", "questions": qs})
    rows.append({"reading_id": "bad", "status": "invalid", "questions": []})
    p = tmp_path / "q.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return p


def test_sample_only_passed_deterministic(tmp_path):
    p = _file(tmp_path)
    a, b = crq.sample(p, 5, 7), crq.sample(p, 5, 7)
    assert a == b and len(a) == 5
    assert all(r["key"] == "c" and r["valid"] == "" and r["question"].endswith("?") for r in a)
    assert len(crq.sample(p, 100, 7)) == 12


def test_summarize_ignores_blank(tmp_path):
    rows = crq.sample(_file(tmp_path), 4, 7)
    rows[0]["valid"], rows[1]["valid"], rows[2]["valid"] = "1", "1", "0"
    out = tmp_path / "s.csv"
    crq.write_csv(rows, out)
    assert crq.summarize(out) == {"n": 3, "valid": 2, "rate": 2 / 3}
