"""Bảng độ chính xác: gom các kết quả đánh giá đã có thành một bảng (chỉ số đếm/tỉ lệ, không câu chữ).

    python scripts/eval_accuracy_table.py      # ghi data/processed/system_eval/accuracy.json và accuracy.md

Nguồn thiếu ghi "chưa có". Kiểm tay đọc cột `valid` (1/0) trong .local/*_check/*.csv (chỉ lấy số đếm; câu chữ dữ
liệu dẫn xuất ở lại .local). Mức khớp giữa bài kiểm tra đầu vào và cấp viết không đo được khi không có người học thật.
"""
import csv
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "processed" / "system_eval"


def _json(root: Path, rel: str):
    p = root / rel
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def csv_rate(path: Path, col: str = "valid") -> dict | None:
    if not Path(path).exists():
        return None
    with open(path, encoding="utf-8-sig", newline="") as f:
        vals = [str(r.get(col, "")).strip() for r in csv.DictReader(f)]
    graded = [v for v in vals if v in ("0", "1")]
    return {"n": len(graded), "ok": graded.count("1"), "rate": graded.count("1") / len(graded) if graded else None}


def _get(d, *path):
    for k in path:
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def build(root: Path = ROOT) -> list[dict]:
    rows = []

    def add(key, aspect, metric, value, data, n=None, note=None, baseline=None):
        rows.append({"key": key, "aspect": aspect, "metric": metric, "value": value, "n": n, "data": data,
                     "baseline": baseline, "note": note if note is not None else (None if value is not None else "chưa có")})

    gec = _json(root, "data/processed/gec/eval_dev_pred.json")
    det = _json(root, "data/processed/gec/eval_dev_pred_detection.json")
    add("gec_f05", "Sửa lỗi (Qwen + LoRA)", "F0.5 sửa lỗi (ERRANT)", _get(gec, "overall", "f05"), "W&I dev",
        note="mốc không sửa gì: F0.5 = 0")
    add("gec_p", "Sửa lỗi (Qwen + LoRA)", "Precision / Recall", _get(gec, "overall", "precision"), "W&I dev",
        note=None if gec is None else f"recall {_get(gec, 'overall', 'recall'):.3f}")
    add("gec_det_f05", "Sửa lỗi (Qwen + LoRA)", "F0.5 phát hiện lỗi (đúng vị trí)", _get(det, "overall", "f05"), "W&I dev")
    kp = _json(root, "data/processed/gec/kc_precision.json")
    add("kc_precision", "Gán KC cho lỗi", "Precision trung bình theo KC (so nhãn vàng)",
        sum(kp.values()) / len(kp) if kp else None, "W&I dev", n=len(kp) if kp else None,
        note=None if not kp else f"thấp nhất {min(kp, key=kp.get)} {min(kp.values()):.2f}, cao nhất "
                                 f"{max(kp, key=kp.get)} {max(kp.values()):.2f}")
    kc = _json(root, "data/processed/system_eval/kc_check.json")
    add("kc_hand", "Gán KC cho lỗi", "Nhãn KC đúng (kiểm tay 100 chỉnh sửa)", _get(kc, "kc_accuracy"),
        "W&I dev, chỉnh sửa của Qwen", n=_get(kc, "n_graded"),
        note=None if kc is None else f"chỉnh sửa hợp lệ {kc['correction_valid_rate']:.0%}")
    try:
        sc = yaml.safe_load((root / "config" / "settings.yaml").read_text(encoding="utf-8"))["scoring"]["eval"]
    except (OSError, KeyError, TypeError):
        sc = None
    add("deberta", "Chấm điểm (DeBERTa)", "MCRMSE 6 tiêu chí, 200 từ đầu (thấp hơn là tốt)", _get(sc, "mcrmse_200w"),
        "ELLIPSE test", baseline=_get(sc, "mcrmse_mean_baseline"))
    cefr = _json(root, "data/processed/cefr/report.json")
    add("cefr_exact", "Ước lượng cấp CEFR", "Đúng cấp", _get(cefr, "test_all", "exact"), "tập test CEFR",
        n=_get(cefr, "test_all", "n"), baseline=_get(cefr, "test_all", "baseline_exact"))
    add("cefr_within1", "Ước lượng cấp CEFR", "Lệch tối đa một nấc", _get(cefr, "test_all", "within_one"),
        "tập test CEFR", n=_get(cefr, "test_all", "n"), baseline=_get(cefr, "test_all", "baseline_within_one"))
    kb = _json(root, "data/processed/kb/search_eval.json")
    groups = _get(kb, "by_group") or {}
    add("kb_recall3", "Truy xuất kho tri thức", "recall@3", _get(kb, "recall"), "50 câu hỏi tự soạn",
        n=_get(kb, "n"), note=", ".join(f"{g} {v['recall']:.2f}" for g, v in groups.items()) or None)
    add("placement_vs_writing", "Kiểm tra đầu vào", "Mức khớp với cấp viết", None, "—",
        note="không đo được: cần người học thật làm cả bài kiểm tra đầu vào và bài viết")
    for key, metric, rel in [("reading_v1", "Câu hỏi đọc hiểu hợp lệ (lần đầu)", ".local/reading_check/sample.csv"),
                             ("reading_v2", "Câu hỏi đọc hiểu hợp lệ (sau khi sửa)", ".local/reading_check/sample_v2_new.csv"),
                             ("vocab_v1", "Bài điền từ hợp lệ (lần đầu)", ".local/vocab_example_check/sample.csv"),
                             ("vocab_v2", "Bài điền từ hợp lệ (sau khi sửa)", ".local/vocab_example_check/sample_v2_new.csv"),
                             ("grammar_v1", "Bài đúng điểm ngữ pháp (lần đầu)", ".local/grammar_point_check/sample.csv"),
                             ("grammar_v2", "Bài đúng điểm ngữ pháp (sau khi sửa)",
                              ".local/grammar_point_check/sample_v2_new.csv")]:
        r = csv_rate(root / rel)
        add(key, "Nội dung sinh / phân loại (kiểm tay)", metric, r and r["rate"], "mẫu ngẫu nhiên",
            n=r and r["n"])
    own = _json(root, ".local/own_exercise_check/summary_qwen_focus.json")
    add("own_exercises", "Nội dung sinh / phân loại (kiểm tay)", "Bài từ lỗi cá nhân hợp lệ (dạng phần in đậm)",
        _get(own, "rate"), "W&I, chỉnh sửa Qwen", n=_get(own, "n"))
    rp = _json(root, "data/processed/roleplay_eval/summary.json")
    add("roleplay_recall", "Thực hành hội thoại", "Tìm thấy lỗi cài sẵn", _get(rp, "recall"), "10 kịch bản tự soạn",
        n=_get(rp, "planted"))
    tg = _json(root, "data/processed/talk_goal_eval/v2.json")
    add("talk_goals", "Thực hành hội thoại", "Chấm mục tiêu khớp nhãn", _get(tg, "accuracy"), "10 hội thoại tự soạn (v2)",
        n=_get(tg, "n"), note=None if tg is None else f"chấm đạt sai {tg['false_pass']}")
    ch = _json(root, "data/processed/chat_eval/summary.json")
    add("explain_exercise", "Giải thích lỗi", "Lời giải thích đúng (chấm tay)", _get(ch, "explain_correct_rate"),
        "40 bài luyện", n=_get(ch, "explain_graded"))
    return rows


def _fmt(v) -> str:
    if v is None:
        return "—"
    return f"{v:.3f}" if isinstance(v, float) else str(v)


def render_md(rows: list[dict]) -> str:
    lines = ["| Khía cạnh | Chỉ số | Giá trị | Mốc so sánh | n | Dữ liệu | Ghi chú |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['aspect']} | {r['metric']} | {_fmt(r['value'])} | {_fmt(r['baseline'])} | "
                     f"{_fmt(r['n'])} | {r['data']} | {r['note'] or ''} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    rows = build()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "accuracy.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT / "accuracy.md").write_text(render_md(rows), encoding="utf-8")
    print(render_md(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
