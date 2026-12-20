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
