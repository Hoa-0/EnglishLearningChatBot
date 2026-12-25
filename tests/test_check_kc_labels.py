"""Kiểm tay 100 chỉnh sửa (gán KC): chọn mẫu đều theo KC, trang HTML offline, tổng hợp kết quả."""
import json

from scripts import check_kc_labels as ck


def edits(n_per_kc=10, kcs=("K1", "K3", "K5")):
    return [{"id": f"{kc}-{i}", "kc": kc, "sentence": f"s {kc} {i}", "orig": "a", "correction": "b",
             "corrected": f"c {kc} {i}", "char_start": 0, "char_end": 1, "type": "R:OTHER"}
            for kc in kcs for i in range(n_per_kc)]


def test_sample_balanced_across_kcs_and_deterministic():
    got = ck.sample(edits(), 9, seed=1)
    assert len(got) == 9 and sorted(e["kc"] for e in got).count("K1") == 3
    assert ck.sample(edits(), 9, seed=1) == got
    few = edits(2, ("K1",)) + edits(10, ("K3",))
    assert len(ck.sample(few, 8, seed=1)) == 8                         # KC thiếu thì KC khác bù


def test_html_is_offline_and_contains_every_item():
    items = ck.sample(edits(), 6, seed=2)
    kcs = [{"code": "K1", "label": "Chính tả"}, {"code": "K3", "label": "Thì"}, {"code": "K5", "label": "Mạo từ"}]
    html = ck.render_html(items, kcs)
    assert html.startswith("<!DOCTYPE html>") and "http://" not in html and "https://" not in html
    data = json.loads(html.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0])
    assert [d["id"] for d in data["items"]] == [e["id"] for e in items] and data["kcs"] == kcs
    assert "localStorage" in html and "text/csv" in html


def test_summarize_accuracy_and_confusion():
    rows = [{"id": "1", "kc": "K1", "sua_dung": "dung", "kc_dung": "dung", "kc_dung_la": ""},
            {"id": "2", "kc": "K1", "sua_dung": "sai", "kc_dung": "sai", "kc_dung_la": "K7"},
            {"id": "3", "kc": "K3", "sua_dung": "khong_chac", "kc_dung": "dung", "kc_dung_la": ""},
            {"id": "4", "kc": "K3", "sua_dung": "", "kc_dung": "", "kc_dung_la": ""}]     # chưa chấm
    s = ck.summarize(rows)
    assert s["n_graded"] == 3 and s["kc_accuracy"] == 2 / 3
    assert s["correction_valid_rate"] == 1 / 3 and s["correction_unsure"] == 1
    assert s["by_kc"]["K1"] == {"n": 2, "kc_ok": 1, "correction_ok": 1}
    assert s["confusions"] == {"K1→K7": 1}


def test_pick_for_kcs_takes_only_requested_kcs_and_skips_checked_items():
    pool = edits(60, ("K7", "K10", "K3"))
    got = ck.pick_for_kcs(pool, ["K7", "K10"], per_kc=50, exclude={"K7-0", "K7-1"}, seed=3)
    assert len(got) == 100 and {e["kc"] for e in got} == {"K7", "K10"}
    assert not {"K7-0", "K7-1"} & {e["id"] for e in got}
    assert sum(e["kc"] == "K7" for e in got) == 50
    assert ck.pick_for_kcs(pool, ["K7", "K10"], per_kc=50, exclude={"K7-0", "K7-1"}, seed=3) == got


def test_decide_counts_valid_and_correctly_labelled_with_wilson_rule():
    def rows(kc, ok, n):              # ok mục vừa sửa đúng vừa đúng nhãn; còn lại: một nửa sai nhãn, một nửa không chắc
        out = [{"id": f"{kc}{i}", "kc": kc, "sua_dung": "dung", "kc_dung": "dung", "kc_dung_la": ""} for i in range(ok)]
        out += [{"id": f"{kc}x{i}", "kc": kc, "sua_dung": "khong_chac" if i % 2 else "dung", "kc_dung": "dung" if i % 2 else "sai",
                 "kc_dung_la": "" if i % 2 else "K8"} for i in range(n - ok)]
        return out
    cfg = {"diagnosis": {"wilson_z": 1.96, "min_wilson_lower": 0.5}}
    d = ck.decide(rows("K7", 32, 50) + rows("K10", 31, 50), cfg)
    assert d["K7"]["n"] == 50 and d["K7"]["ok"] == 32 and d["K7"]["keep"] is True      # cận dưới ≈ 0,502
    assert d["K10"]["ok"] == 31 and d["K10"]["keep"] is False                         # cận dưới ≈ 0,482
    assert d["K7"]["wilson_lower"] > 0.5 > d["K10"]["wilson_lower"]


def test_html_title_and_storage_key_can_differ_from_the_first_round():
    html = ck.render_html(edits(1, ("K7",)), [{"code": "K7", "label": "Từ"}], title="Kiểm tay K7, K10",
                          key="kc_check_k7_k10", result="ket_qua_k7_k10.csv")
    assert "<title>Kiểm tay K7, K10</title>" in html and "KEY='kc_check_k7_k10'" in html
    assert "a.download='ket_qua_k7_k10.csv'" in html and "kc_check_v1" not in html
    assert "<title>Kiểm tay 100 chỉnh sửa</title>" in ck.render_html([], [])          # trang đợt đầu giữ nguyên


def test_sheet_rows_mark_the_edit_and_leave_grading_columns_empty():
    items = [{"id": "A-1#0", "kc": "K7", "sentence": "I have many informations.", "orig": "informations",
              "correction": "information", "corrected": "I have much information.", "char_start": 12, "char_end": 24},
             {"id": "A-2#0", "kc": "K10", "sentence": "I want go home.", "orig": "", "correction": "to",
              "corrected": "I want to go home.", "char_start": 7, "char_end": 7}]
    rows = ck.sheet_rows(items, {"K7": "Chọn từ", "K10": "Câu phức"})
    assert list(rows[0])[:2] == ["id", "kc"] and {"sua_dung", "kc_dung", "kc_dung_la", "ghi_chu"} <= set(rows[0])
    assert rows[0]["cau"] == "I have many [informations]." and rows[0]["sua_thanh"] == "information"
    assert rows[1]["cau"] == "I want [^]go home." and rows[1]["cho_sua"] == "(thêm)" and rows[1]["ky_nang"] == "Câu phức"
    assert all(r["sua_dung"] == r["kc_dung"] == r["kc_dung_la"] == r["ghi_chu"] == "" for r in rows)
