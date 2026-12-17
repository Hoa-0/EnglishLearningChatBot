"""Khối corrections trong kết quả bài viết, quyết định chấp nhận/bỏ qua, bản đã sửa."""
import json

import pytest

from src.bkt.store import get_mastery, save_diagnosis
from tests.api.conftest import FIRST, h

TEXT = ("She go to school and she like it. " + " ".join(["Word"] * 150) + ".")
PREC = {"K4": 0.78, "K7": 0.56}


def _edit(orig, correction, kc, nth_char=None, typ="R:VERB:SVA"):
    i = TEXT.index(orig) if nth_char is None else nth_char
    return {"sentence": 0, "type": typ, "orig": orig, "correction": correction, "kc": kc,
            "o_start": 0, "o_end": 1, "char_start": i, "char_end": i + len(orig)}


EDITS = [_edit("go", "goes", "K4"),
         {"sentence": 0, "type": "M:PUNCT", "orig": "", "correction": ",", "kc": "K11", "o_start": 4, "o_end": 4,
          "char_start": TEXT.index("and"), "char_end": TEXT.index("and")},
         _edit("like", "likes", None, typ="R:OTHER")]


@pytest.fixture(autouse=True)
def _prec(monkeypatch):
    import server.corrections as corr
    monkeypatch.setattr(corr, "kc_precision", lambda settings=None: dict(PREC))


def essay_with(con, edits=EDITS, user="Lan", **extra):
    diag = {"counts": {"K4": 1}, "edits": edits, "mastery": {"K4": 0.3}, "mastery_deberta": {"K4": 0.375},
            "adjusted": ["K4"], "rates": {}, "precision": PREC, "n_words": 159, "seconds": 1.0, **extra}
    eid, _ = save_diagnosis(con, user, TEXT, FIRST, prompt="p", diag=diag)
    return eid


def get(client, eid, user="Lan"):
    return client.get(f"/api/essays/{eid}", headers=h(user))


def put(client, eid, decisions, source="single", user="Lan"):
    return client.put(f"/api/essays/{eid}/decisions", json={"decisions": decisions, "source": source}, headers=h(user))


def test_corrections_view_fields(client, con):
    c = get(client, essay_with(con)).json()["corrections"]
    e0, e1, e2 = c["edits"]
    assert e0["index"] == 0 and e0["severity"] == "error" and e0["group"] == "grammar" and e0["decision"] is None
    assert e0["label"] == "Chia động từ theo chủ ngữ" and TEXT[e0["char_start"]:e0["char_end"]] == "go"
    assert e1["severity"] == "suggestion" and e1["group"] == "cohesion"            # K11 không có precision
    assert e2["severity"] == "suggestion" and e2["group"] == "other" and e2["label"] == "Chỉnh sửa khác"
    assert c["summary"] == {"errors": 1, "suggestions": 2, "decided": 0}
    assert [g["key"] for g in c["groups"]][-1] == "other"


def test_no_diag_corrections_null(client, con):
    eid, _ = save_diagnosis(con, "Lan", TEXT, FIRST, prompt="p")
    assert get(client, eid).json()["corrections"] is None


def test_misaligned_edit_not_shown(client, con):
    bad = dict(EDITS[0], char_start=0, char_end=2)                                # "Sh" != "go"
    c = get(client, essay_with(con, edits=[bad, EDITS[2]])).json()["corrections"]
    assert [e["index"] for e in c["edits"]] == [1]


def test_old_diag_rebuilt_once(client, con):
    sents_fixed = ["She goes to school and she likes it.", " ".join(["Word"] * 150) + "."]
    old = [{"sentence": 0, "type": "UNK", "orig": "it.", "correction": "it.", "kc": None}]
    eid = essay_with(con, edits=old, corrected=sents_fixed)
    c = get(client, eid).json()["corrections"]
    pairs = {(e["orig"], e["correction"]) for e in c["edits"]}
    assert ("go", "goes") in pairs and ("like", "likes") in pairs
    d = json.loads(con.execute("SELECT data FROM essay_diag WHERE essay_id = ?", (eid,)).fetchone()[0])
    assert d["edits_rebuilt"] is True and d["mastery"] == {"K4": 0.3} and d["counts"] == {"K4": 1}
    assert d["counts_display"]["K4"] == 2
    assert get(client, eid).json()["tech"]["diag"]["edits_rebuilt"] is True
    before = con.execute("SELECT data FROM essay_diag WHERE essay_id = ?", (eid,)).fetchone()[0]
    get(client, eid)
    assert con.execute("SELECT data FROM essay_diag WHERE essay_id = ?", (eid,)).fetchone()[0] == before


def test_old_diag_sentence_mismatch_null(client, con):
    old = [{"sentence": 0, "type": "UNK", "orig": "it.", "correction": "it.", "kc": None}]
    eid = essay_with(con, edits=old, corrected=["only one sentence."])
    r = get(client, eid)
    assert r.status_code == 200 and r.json()["corrections"] is None and r.json()["sentences"] is not None


def test_decisions_roundtrip(client, con):
    eid = essay_with(con)
    r = put(client, eid, [{"index": 0, "decision": "accept"}, {"index": 1, "decision": "ignore"}])
    assert r.status_code == 200
    assert r.json()["corrected_text"].startswith("She goes to school and she like it.")
    c = get(client, eid).json()["corrections"]
    assert [e["decision"] for e in c["edits"]] == ["accept", "ignore", None] and c["summary"]["decided"] == 2
    put(client, eid, [{"index": 0, "decision": None}])
    assert get(client, eid).json()["corrections"]["edits"][0]["decision"] is None


def test_bulk_does_not_override_single(client, con):
    eid = essay_with(con)
    put(client, eid, [{"index": 0, "decision": "ignore"}])
    put(client, eid, [{"index": 0, "decision": "accept"}, {"index": 2, "decision": "accept"}], source="bulk")
    rows = dict(((i, (d, s)) for i, d, s in con.execute(
        "SELECT edit_index, decision, source FROM edit_decision WHERE essay_id = ?", (eid,))))
    assert rows == {0: ("ignore", "single"), 2: ("accept", "bulk")}


def test_reset_clears(client, con):
    eid = essay_with(con)
    put(client, eid, [{"index": 0, "decision": "accept"}])
    r = client.post(f"/api/essays/{eid}/decisions/reset", headers=h())
    assert r.status_code == 200 and r.json()["decisions"] == {}
    assert con.execute("SELECT COUNT(*) FROM edit_decision").fetchone()[0] == 0


def test_corrected_modes(client, con):
    eid = essay_with(con)
    put(client, eid, [{"index": 2, "decision": "accept"}])
    g = lambda m: client.get(f"/api/essays/{eid}/corrected", params={"mode": m}, headers=h()).json()["text"]
    assert g("accepted").startswith("She go to school and she likes it.")
    assert g("errors").startswith("She goes to school and she like it.")
    assert g("all").startswith("She goes to school, and she likes it.")
    assert client.get(f"/api/essays/{eid}/corrected", params={"mode": "x"}, headers=h()).status_code == 422


@pytest.mark.parametrize("items", [[{"index": -1, "decision": "accept"}], [{"index": 3, "decision": "accept"}],
                                   [{"index": 0, "decision": "accept"}, {"index": 0, "decision": "ignore"}],
                                   [{"index": 0, "decision": "maybe"}]])
def test_decisions_validation(client, con, items):
    eid = essay_with(con)
    assert put(client, eid, items).status_code == 422
    assert con.execute("SELECT COUNT(*) FROM edit_decision").fetchone()[0] == 0


def test_decisions_other_user_or_no_diag(client, con):
    eid = essay_with(con, user="Minh")
    assert put(client, eid, [{"index": 0, "decision": "accept"}], user="Lan").status_code == 404
    plain, _ = save_diagnosis(con, "Lan", TEXT, FIRST, prompt="p")
    assert put(client, plain, [{"index": 0, "decision": "accept"}]).status_code == 409


def test_decisions_do_not_change_mastery(client, con):
    eid = essay_with(con)
    before = get_mastery(con, "Lan")
    put(client, eid, [{"index": 0, "decision": "accept"}])
    assert get_mastery(con, "Lan") == before


def test_utf16_offsets_for_browser(client, con):
    text = "Nice 😀 day. She go home. " + " ".join(["Word"] * 150) + "."
    i = text.index("go")
    ed = [{"sentence": 1, "type": "R:VERB:SVA", "orig": "go", "correction": "goes", "kc": "K4",
           "o_start": 1, "o_end": 2, "char_start": i, "char_end": i + 2}]
    eid, _ = save_diagnosis(con, "Lan", text, FIRST, prompt="p", diag={"edits": ed, "counts": {"K4": 1}})
    e = get(client, eid).json()["corrections"]["edits"][0]
    u = text.encode("utf-16-le")
    assert u[2 * e["js_start"]:2 * e["js_end"]].decode("utf-16-le") == "go"
    assert e["js_start"] == e["char_start"] + 1                    # emoji = 2 đơn vị UTF-16
