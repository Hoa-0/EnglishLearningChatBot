"""Bảng độ chính xác: gom kết quả đã có (chỉ số đếm), nguồn thiếu ghi 'chưa có', bảng markdown."""
import json

from scripts import eval_accuracy_table as pa


def _write(root, rel, data):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        p.write_text(data, encoding="utf-8-sig")
    else:
        p.write_text(json.dumps(data), encoding="utf-8")


def test_csv_rate(tmp_path):
    _write(tmp_path, "a.csv", "x,valid\n1,1\n2,0\n3,1\n4,\n")
    assert pa.csv_rate(tmp_path / "a.csv") == {"n": 3, "ok": 2, "rate": 2 / 3}
    assert pa.csv_rate(tmp_path / "missing.csv") is None


def test_build_reads_sources_and_marks_missing(tmp_path):
    _write(tmp_path, "data/processed/gec/eval_dev_pred.json", {"overall": {"precision": 0.58, "recall": 0.42, "f05": 0.54}})
    _write(tmp_path, "data/processed/kb/search_eval.json",
           {"recall": 0.9, "n": 50, "by_group": {"grammar": {"n": 30, "recall": 0.93}}})
    _write(tmp_path, ".local/reading_check/sample_v2_new.csv", "q,valid\n1,1\n2,1\n3,0\n")
    rows = pa.build(tmp_path)
    by = {r["key"]: r for r in rows}
    assert by["gec_f05"]["value"] == 0.54 and by["kb_recall3"]["value"] == 0.9
    assert by["reading_v2"]["value"] == 2 / 3 and by["reading_v2"]["n"] == 3
    assert by["cefr_exact"]["value"] is None and by["cefr_exact"]["note"] == "chưa có"
    assert by["placement_vs_writing"]["value"] is None and "người học thật" in by["placement_vs_writing"]["note"]


def test_markdown_table_has_every_row(tmp_path):
    rows = pa.build(tmp_path)
    md = pa.render_md(rows)
    assert md.count("\n|") >= len(rows) and "| Khía cạnh |" in md
