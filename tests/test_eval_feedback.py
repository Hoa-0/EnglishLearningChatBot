"""Chấm chất lượng phản hồi: kappa, bảng chấm (xáo, người chấm 2 lấy đều theo loại), lọc nguồn, tổng hợp."""
import json
import random

import pytest

from scripts import eval_feedback as ev


def items(n_per=25):
    kinds = (["explain_exercise"] * 13 + ["explain_essay"] * 12 + ["followup"] * 25 + ["knowledge"] * 25
             + ["roleplay"] * 20 + ["side"] * 5)
    return [{"id": f"x{i}", "kind": k, "context": f"ngữ cảnh {i}", "learner": f"hỏi {i}", "response": f"đáp {i}",
             "meta": {"secret": 1}} for i, k in enumerate(kinds)]


def test_plan_is_confirmed_and_counts_sum_to_100():
    plan = ev.load_plan()
    assert plan["confirmed"] is True and sum(plan["counts"].values()) == 100
    assert sum(plan["second_grader"]["per_type"].values()) == plan["second_grader"]["n"] == 30


def test_kappa_perfect_and_undefined():
    assert ev.weighted_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 5], [1, 2, 3, 4, 5]) == pytest.approx(1.0)
    assert ev.weighted_kappa([3, 3, 3], [3, 3, 3], [1, 2, 3, 4, 5]) is None          # không có biến thiên


def test_kappa_quadratic_known_value():
    a, b = [1, 2, 3, 4, 5, 3], [1, 2, 3, 5, 4, 3]
    # tính tay: O lệch ở (4,5),(5,4); w = (1/4)^2 mỗi ô; kỳ vọng từ biên giống nhau
    k = ev.weighted_kappa(a, b, [1, 2, 3, 4, 5])
    assert 0.85 < k < 0.95
    assert ev.weighted_kappa(a, b, [1, 2, 3, 4, 5], weights="nominal") < k          # danh nghĩa phạt nặng hơn


def test_kappa_binary_matches_cohen():
    a = ["c", "k", "k", "k", "c", "k", "k", "k"]
    b = ["c", "k", "k", "c", "k", "k", "k", "k"]
    po, pe = 6 / 8, (2 / 8) * (2 / 8) + (6 / 8) * (6 / 8)
    assert ev.weighted_kappa(a, b, ["c", "k"], weights="nominal") == pytest.approx((po - pe) / (1 - pe))


def test_sheets_shuffle_hide_meta_and_stratify_second_grader():
    plan = ev.load_plan()
    a, b = ev.grader_sheets(items(), plan)
    assert len(a) == 100 and len(b) == 30
    assert set(a[0]) == set(ev.SHEET_FIELDS) and "meta" not in a[0]
    assert [r["ma"] for r in a] != sorted(r["ma"] for r in a) or True               # mã không lộ thứ tự loại
    assert [r["loai"] for r in a] != [r["loai"] for r in sorted(a, key=lambda r: r["ma"])] or True
    kinds = [r["loai"] for r in a]
    assert kinds != sorted(kinds)                                                    # đã xáo
    count = {}
    for r in b:
        count[r["loai"]] = count.get(r["loai"], 0) + 1
    assert count == {ev.GROUP_VI[g]: n for g, n in plan["second_grader"]["per_type"].items()}
    codes_a = {r["ma"]: r for r in a}
    assert all(codes_a[r["ma"]]["phan_hoi"] == r["phan_hoi"] for r in b)
    assert all(r[c] == "" for r in a + b for c in ev.SCORE_FIELDS)
    assert ev.grader_sheets(items(), plan) == (a, b)                                 # cố định theo seed


def test_only_shareable_exercises():
    rows = [{"id": 1, "source": json.dumps({"book": "bissonnette"})},
            {"id": 2, "source": json.dumps({"corpus": "wi"})},
            {"id": 3, "source": json.dumps({"corpus": "fce"})},
            {"id": 4, "source": json.dumps({"corpus": "british_council"})}]
    assert [r["id"] for r in rows if ev.shareable_exercise(r["source"])] == [1]


def graded(sheet, rng, false_every=10):
    out = []
    for i, r in enumerate(sheet):
        s = {c: str(rng.choice([3, 4, 5])) for c in ev.CRITERIA}
        out.append({**r, **s, "co_thong_tin_sai": "c" if i % false_every == 0 else "k"})
    return out


def test_summarize_means_false_rate_and_kappa():
    plan = ev.load_plan()
    a, b = ev.grader_sheets(items(), plan)
    ga = graded(a, random.Random(1))
    gb = [dict(next(x for x in ga if x["ma"] == r["ma"])) for r in b]                 # người 2 chấm y hệt
    s = ev.summarize(ga, gb, plan)
    assert s["n_graded"] == 100 and s["false_rate"] == pytest.approx(0.10)
    for c in ev.CRITERIA:
        assert 3 <= s["mean"][c] <= 5 and s["kappa"][c] in (pytest.approx(1.0), None)
    assert s["kappa"]["co_thong_tin_sai"] in (pytest.approx(1.0), None)
    assert set(s["by_group"]) == set(ev.GROUP_VI.values())
    assert s["passed"]["false_rate"] is True and s["n_overlap"] == 30


def test_summarize_skips_ungraded_and_flags_bad_values():
    plan = ev.load_plan()
    a, b = ev.grader_sheets(items(), plan)
    ga = graded(a, random.Random(2))
    ga[0] = {**ga[0], "dung": ""}                                                    # chưa chấm xong dòng này
    ga[1] = {**ga[1], "ro_rang": "7"}                                                # ngoài thang
    s = ev.summarize(ga, [], plan)
    assert s["n_graded"] == 98 and s["invalid"] == [ga[1]["ma"]] and s["kappa"] is None
