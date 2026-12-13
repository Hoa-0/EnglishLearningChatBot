"""Bài tập sinh từ lỗi trong bài viết của chính người học."""
import json

from personal_helpers import diagnose, make_db
from src.personal.own_exercises import build_own_exercises, variants_from_essay
from src.planner.path import ExerciseBank

PREC = {"K2": 0.8, "K4": 0.9, "K5": 0.7, "K7": 0.4}
CLEAN = {"min_words": 4, "max_words": 30}


def _e(text, sent, orig, cor, kc, etype, start_at=0):
    s = text.index(orig, start_at)
    return {"sentence": sent, "type": etype, "orig": orig, "correction": cor, "kc": kc,
            "char_start": s, "char_end": s + len(orig)}


TEXT = "I like my town very much. She go to the big school with me every days."
DIAG = {"edits": [_e(TEXT, 1, "go", "goes", "K4", "R:VERB:SVA"),
                  _e(TEXT, 1, "days", "day", "K5", "R:NOUN:NUM"),
                  _e(TEXT, 0, "like", "love", "K7", "R:VERB")]}


def test_variant_keeps_only_target_error():
    vs = dict(variants_from_essay(TEXT, DIAG, PREC, 0.5, CLEAN))
    assert set(vs) == {0, 1}                                      # K7 precision 0,4 bị bỏ
    assert vs[0].kc == "K4" and vs[0].wrong == "She go to the big school with me every day."
    assert vs[0].correct == "She goes to the big school with me every day."
    assert vs[1].wrong == "She goes to the big school with me every days."


def test_low_precision_kc_skipped():
    assert variants_from_essay(TEXT, DIAG, {**PREC, "K4": 0.4, "K5": 0.4}, 0.5, CLEAN) == []


def test_unknown_and_other_types_skipped():
    d = {"edits": [{**DIAG["edits"][0], "type": "R:OTHER"}, {**DIAG["edits"][1], "type": "UNK"}]}
    assert variants_from_essay(TEXT, d, PREC, 0.5, CLEAN) == []


def test_no_spans_or_no_diag_no_exercises(tmp_path):
    no_span = {"edits": [{k: v for k, v in DIAG["edits"][0].items() if not k.startswith("char_")}]}
    assert variants_from_essay(TEXT, no_span, PREC, 0.5, CLEAN) == []
    con = make_db(tmp_path)
    eid, m = diagnose(con, text=TEXT)
    assert build_own_exercises(con, "u", eid, TEXT, None, m, PREC, 0.5, CLEAN) == 0


def _own(con):
    return [dict(r) for r in con.execute("SELECT * FROM exercise WHERE owner_user_id IS NOT NULL ORDER BY id")]


def test_build_is_idempotent_and_owned(tmp_path):
    con = make_db(tmp_path)
    eid, m = diagnose(con, text=TEXT)
    assert build_own_exercises(con, "u", eid, TEXT, DIAG, m, PREC, 0.5, CLEAN) == 4
    assert build_own_exercises(con, "u", eid, TEXT, DIAG, m, PREC, 0.5, CLEAN) == 0
    rows = _own(con)
    assert {r["owner_user_id"] for r in rows} == {"u"} and {r["type"] for r in rows} == {"choose", "fix"}
    src = json.loads(rows[0]["source"])
    assert src["corpus"] == "own" and src["essay_id"] == eid and src["edit_index"] == 0
    assert rows[0]["difficulty"] == m["K4"]
    assert not any(e["id"] in {r["id"] for r in rows} for e in ExerciseBank.from_db(con).candidates("K4"))


def test_save_diagnosis_generates(tmp_path, monkeypatch):
    import src.personal.own_exercises as own
    monkeypatch.setattr(own, "kc_precision", lambda cfg=None: PREC)
    con = make_db(tmp_path)
    diagnose(con, text=TEXT, diag=DIAG)
    assert len(_own(con)) == 4
