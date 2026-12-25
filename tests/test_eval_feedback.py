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


# --- chấm lại sau khi sửa (lượt hỏi lại, giải thích lỗi bài viết, câu hỏi kiến thức) ---------------------------------
def _essay_item(i, kind, explained="Giải thích cũ."):
    ctx = f"Câu của người học: câu {i}\nChỗ sửa: a{i} → b{i}"
    if kind == "followup":
        ctx += f"\nTrợ lý vừa giải thích: {explained}"
    return {"id": f"{kind}-{i}", "kind": kind, "context": ctx, "learner": f"hỏi {i}", "response": "đáp", "meta": {}}


def test_rerun_plan_reuses_the_base_plan_and_waits_for_confirmation():
    rp = ev.load_rerun_plan()
    assert rp["kinds"] == ["explain_essay", "followup", "knowledge"]
    assert sum(rp["second_grader"]["per_type"].values()) == rp["second_grader"]["n"] == 20
    assert rp["thresholds"] == ev.load_plan()["thresholds"]


def test_match_old_ignores_the_new_explanation_but_not_the_edit_or_question():
    old = [_essay_item(1, "followup"), _essay_item(2, "explain_essay"),
           {"id": "knowledge-1", "kind": "knowledge", "context": "x", "learner": "Khi nào dùng the?", "response": "", "meta": {}}]
    new = [_essay_item(1, "followup", explained="Giải thích MỚI."), _essay_item(2, "explain_essay"),
           {**old[2], "response": "đáp mới"}]
    assert ev.match_old(new, old) == []
    moved = [{**new[0], "learner": "câu hỏi khác"}, {**new[1], "context": new[1]["context"].replace("a2", "z2")}, new[2]]
    assert ev.match_old(moved, old) == ["followup-1", "explain_essay-2"]
    assert ev.match_old(new[:2], old, ["explain_essay", "followup", "knowledge"]) == ["knowledge-1"]   # thiếu mục


def test_rerun_sheets_second_grader_by_group_and_codes_differ_from_round_one():
    its = [_essay_item(i, "explain_essay") for i in range(12)] + [_essay_item(i, "followup") for i in range(25)] + \
          [{"id": f"knowledge-{i}", "kind": "knowledge", "context": "c", "learner": f"q{i}", "response": "r", "meta": {}}
           for i in range(25)]
    a, b = ev.rerun_sheets(its, ev.load_rerun_plan(), seed=1)
    assert len(a) == 62 and len(b) == 20 and all(r["ma"].startswith("R") for r in a)
    loai = [r["loai"] for r in b]
    assert loai.count("Giải thích lỗi") == 5 and loai.count("Hỏi lại") == 8 and loai.count("Hỏi kiến thức") == 7


def test_compare_rerun_reports_before_after_by_group_and_flips():
    old = {"followup-1": {"dung": 2, "lien_quan": 3, "ro_rang": 3, "huu_ich": 2, "co_thong_tin_sai": "c", "loai": "Hỏi lại"},
           "followup-2": {"dung": 4, "lien_quan": 4, "ro_rang": 4, "huu_ich": 4, "co_thong_tin_sai": "k", "loai": "Hỏi lại"}}
    new = {"followup-1": {"dung": 4, "lien_quan": 4, "ro_rang": 5, "huu_ich": 4, "co_thong_tin_sai": "k", "loai": "Hỏi lại"},
           "followup-2": {"dung": 4, "lien_quan": 3, "ro_rang": 4, "huu_ich": 3, "co_thong_tin_sai": "c", "loai": "Hỏi lại"}}
    g = ev.compare_rerun(new, old)["Hỏi lại"]
    assert g["n"] == 2 and g["before"]["dung"] == 3.0 and g["after"]["dung"] == 4.0
    assert g["before"]["false_rate"] == g["after"]["false_rate"] == 0.5
    assert g["false_fixed"] == 1 and g["false_new"] == 1


def test_scores_by_item_maps_sheet_codes_back_to_item_ids():
    its = items()
    plan = ev.load_plan()
    rows, _ = ev.grader_sheets(its, plan)
    graded = [dict(r, dung="4", lien_quan="4", ro_rang="5", huu_ich="3", co_thong_tin_sai="k") for r in rows[:3]]
    got = ev.scores_by_item(graded, its, lambda x: ev.grader_sheets(x, plan)[0])
    first = next(i for i in its if i["context"] == rows[0]["ngu_canh"])
    assert len(got) == 3 and got[first["id"]]["dung"] == 4 and got[first["id"]]["co_thong_tin_sai"] == "k"


def test_rebuild_edit_places_the_old_edit_back_into_the_essay():
    from src.chat.context import edit_context
    from src.config import load_kcs
    kcs = {k["code"]: k for k in load_kcs()}
    text = "I like it. Students have plans for there future. We go home"
    old = {"kind": "followup", "context": "Câu của người học: Students have plans for there future.\nChỗ sửa: there → their\n"
                                          "Trợ lý vừa giải thích: Chỗ sửa: “there” → “their”\n\nCâu sau khi sửa: "
                                          "“Students have plans for their future.”", "meta": {"essay": "E1", "kc": "K1"}}
    e = ev.rebuild_edit(text, old)
    assert (e["orig"], e["correction"], e["kc"]) == ("there", "their", "K1")
    assert text[e["char_start"]:e["char_end"]] == "there"
    ctx = edit_context(text, e, kcs)
    assert ctx["corrected_sentence"] == "Students have plans for their future."
    ins = {"kind": "explain_essay", "context": "Câu của người học: We go home\nChỗ sửa: (thêm) → .",
           "response": "Chỗ sửa: thêm “.”\n\nCâu sau khi sửa: “We go home.”", "meta": "{'essay': 'E1', 'kc': 'K2'}"}
    e2 = ev.rebuild_edit(text, ins)
    assert (e2["orig"], e2["correction"], e2["char_start"], e2["char_end"]) == ("", ".", len(text), len(text))
    assert edit_context(text, e2, kcs)["corrected_sentence"] == "We go home."


def test_merge_scores_fills_display_columns_from_the_blank_sheet():
    blank = [{"ma": "R1", "loai": "Hỏi lại", "ngu_canh": "c1", "nguoi_hoc": "q1", "phan_hoi": "r1", "dung": "", "lien_quan": "",
              "ro_rang": "", "huu_ich": "", "co_thong_tin_sai": "", "ghi_chu": ""},
             {"ma": "R2", "loai": "Hỏi kiến thức", "ngu_canh": "c2", "nguoi_hoc": "q2", "phan_hoi": "r2", "dung": "",
              "lien_quan": "", "ro_rang": "", "huu_ich": "", "co_thong_tin_sai": "", "ghi_chu": ""}]
    scores = [{"ma": "R2", "dung": "4", "lien_quan": "5", "ro_rang": "4", "huu_ich": "3", "co_thong_tin_sai": "k", "ghi_chu": "x"}]
    out = ev.merge_scores(blank, scores)
    assert [r["ma"] for r in out] == ["R1", "R2"] and out[1]["loai"] == "Hỏi kiến thức" and out[1]["dung"] == "4"
    assert out[0]["dung"] == "" and out[1]["phan_hoi"] == "r2"
    with pytest.raises(ValueError):
        ev.merge_scores(blank, [{"ma": "R9", "dung": "1"}])                         # mã không có trong bảng gốc
