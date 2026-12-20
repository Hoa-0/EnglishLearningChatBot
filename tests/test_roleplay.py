"""Thực hành hội thoại đóng vai (P3 phần B): tình huống, lượt, câu hỏi phụ, sổ lỗi, tóm tắt, không đổi mastery."""
import re

import pytest
import yaml

from src.bkt.store import get_mastery
from src.chat import roleplay as rp
from src.config import ROOT, load_edges, load_kcs, load_settings
from src.db import connect, create_schema, load_graph

SCENARIOS = ROOT / "data" / "curated" / "practice_eval_scenarios.yaml"


@pytest.fixture
def con(tmp_path):
    c = connect(tmp_path / "rp.db")
    create_schema(c)
    load_graph(c, load_kcs(), load_edges())
    c.executemany("INSERT INTO mastery(user_id, kc, p) VALUES (?,?,?)", [("Lan", k["code"], 0.4) for k in load_kcs()])
    c.commit()
    yield c
    c.close()


@pytest.fixture
def settings():
    return load_settings()


@pytest.fixture
def situations(settings):
    return rp.load_situations(settings)


class FakeLLM:
    def __init__(self, replies=None, fail=False):
        self.replies, self.fail, self.calls = list(replies or []), fail, []

    def __call__(self, messages, max_new_tokens=100):
        self.calls.append(messages)
        if self.fail:
            raise RuntimeError("máy tắt")
        return self.replies.pop(0) if self.replies else "Sure! Anything else?"


def edit(text, orig, correction, kc, typ="R:OTHER"):
    i = re.search(rf"(?<!\w){re.escape(orig)}(?!\w)", text).start()
    return {"orig": orig, "correction": correction, "kc": kc, "type": typ, "char_start": i, "char_end": i + len(orig),
            "sentence": 0}                                   # Diagnoser gắn chỉ số câu cho mọi chỉnh sửa


def test_situations_file_valid(situations):
    assert len(situations) == 10
    assert {s["cefr"] for s in situations.values()} == {"A2", "B1", "B2"}
    for s in situations.values():
        assert s["opening"] and s["bot_role"] and s["role_vi"] and s["setting"] and s["title_vi"] and s["vocab"]


def test_load_situations_rejects_missing_role_vi(settings, tmp_path):
    p = tmp_path / "s.yaml"
    sit = {"id": "x", "cefr": "A2", "title_vi": "t", "bot_role": "a waiter", "setting": "s",
           "learner_goal_vi": "g", "opening": "Hi", "vocab": ["menu"]}
    p.write_text(yaml.safe_dump({"situations": [sit]}), encoding="utf-8")
    with pytest.raises(ValueError, match="role_vi"):
        rp.load_situations(settings, p)


def test_eval_scenarios_cover_each_situation_once(situations):
    scs = yaml.safe_load(SCENARIOS.read_text(encoding="utf-8"))["scenarios"]
    assert sorted(s["situation"] for s in scs) == sorted(situations)
    codes = {k["code"] for k in load_kcs()}
    for s in scs:
        for t in s["turns"]:
            for e in t["errors"]:
                assert e["kc"] in codes
                hits = re.findall(rf"(?<!\w){re.escape(e['orig'])}(?!\w)", t["text"])
                assert len(hits) >= e["occurrence"], (s["id"], e)


def test_mastery_weight_must_be_zero(settings):
    assert settings["roleplay"]["mastery_weight"] == 0
    rp.check_mastery_weight(settings)
    bad = {**settings, "roleplay": {**settings["roleplay"], "mastery_weight": 0.3}}
    with pytest.raises(ValueError):
        rp.check_mastery_weight(bad)


def test_is_side_question():
    assert rp.is_side_question("Từ 'hóa đơn' tiếng Anh là gì vậy?", 2)
    assert rp.is_side_question("Mình muốn đòi hoàn tiền thì nói thế nào cho lịch sự?", 2)
    assert not rp.is_side_question("Hi, I want an iced coffee at Green Leaf Café, please.", 2)
    assert not rp.is_side_question("cam on", 2)                 # không dấu: coi là lượt hội thoại


def test_clean_reply_strips_role_prefix_and_learner_lines():
    assert rp.clean_reply("Waiter: Sure! What size?\nLearner: Large please.", 600) == "Sure! What size?"
    assert rp.clean_reply("  Of course.  ", 600) == "Of course."
    assert len(rp.clean_reply("a " * 500, 50)) <= 50


def test_role_messages_has_role_rules_and_skips_side_turns(situations, settings):
    s = situations["cafe_order"]
    turns = [{"role": "bot", "text": s["opening"], "side": 0}, {"role": "user", "text": "A coffee, please.", "side": 0},
             {"role": "bot", "text": "Hot or iced?", "side": 0},
             {"role": "user", "text": "Từ 'đá' tiếng Anh là gì?", "side": 1}, {"role": "side", "text": "ice", "side": 0},
             {"role": "user", "text": "Iced, please.", "side": 0}]
    msgs = rp.role_messages(s, turns, settings)
    system = msgs[0]["content"]
    assert msgs[0]["role"] == "system" and s["bot_role"] in system and "Never correct" in system
    assert settings["roleplay"]["level_guides"]["A2"] in system
    body = [(m["role"], m["content"]) for m in msgs[1:]]
    assert body == [("assistant", s["opening"]), ("user", "A coffee, please."), ("assistant", "Hot or iced?"),
                    ("user", "Iced, please.")]


def test_start_turn_logs_errors_without_mastery(con, settings, situations):
    before = get_mastery(con, "Lan")
    sid = rp.start(con, "Lan", "cafe_order", settings, situations)
    s = rp.get(con, "Lan", sid)
    assert s["status"] == "active" and [t["role"] for t in s["turns"]] == ["bot"]
    text = "Hi, I want a iced coffee and two cake, please."
    found = [edit(text, "a", "an", "K5", "R:DET"), edit(text, "cake", "cakes", "K13", "R:NOUN:NUM")]
    llm = FakeLLM(["Sure! Hot or iced?"])
    new = rp.take_turn(con, "Lan", sid, text, find_errors=lambda t: found, llm=llm, side_answer=None,
                       settings=settings, situations=situations)
    assert [t["role"] for t in new] == ["user", "bot"] and new[1]["text"] == "Sure! Hot or iced?"
    assert [e["kc"] for e in new[0]["errors"]] == ["K5", "K13"]
    rows = con.execute("SELECT kc, source, original, correction FROM error_log WHERE user_id = 'Lan' ORDER BY id").fetchall()
    assert [(r["kc"], r["source"]) for r in rows] == [("K5", "conversation"), ("K13", "conversation")]
    assert rows[0]["original"] == text and rows[0]["correction"] == "Hi, I want an iced coffee and two cake, please."
    assert get_mastery(con, "Lan") == before


def test_side_question_answers_in_vietnamese_without_detection(con, settings, situations):
    sid = rp.start(con, "Lan", "clothes_shop", settings, situations)
    called = []
    new = rp.take_turn(con, "Lan", sid, "Từ 'hóa đơn' tiếng Anh là gì vậy?",
                       find_errors=lambda t: called.append(t) or [], llm=FakeLLM(),
                       side_answer=lambda q, s: ("“Hóa đơn” là receipt.", "llm"), settings=settings,
                       situations=situations)
    assert called == [] and [t["role"] for t in new] == ["user", "side"]
    assert new[0]["side"] == 1 and new[1]["text"].startswith("“Hóa đơn” là receipt.")
    assert new[1]["text"].endswith(rp.RETURN_LINE.format(role=situations["clothes_shop"]["role_vi"]))
    assert situations["clothes_shop"]["bot_role"] not in new[1]["text"]
    assert con.execute("SELECT COUNT(*) FROM error_log").fetchone()[0] == 0


def test_llm_failure_stores_nothing(con, settings, situations):
    sid = rp.start(con, "Lan", "cafe_order", settings, situations)
    with pytest.raises(rp.RoleplayError):
        rp.take_turn(con, "Lan", sid, "A tea, please.", find_errors=lambda t: [], llm=FakeLLM(fail=True),
                     side_answer=None, settings=settings, situations=situations)
    assert len(rp.get(con, "Lan", sid)["turns"]) == 1
    assert con.execute("SELECT COUNT(*) FROM error_log").fetchone()[0] == 0


def test_end_summary_by_kc_and_vocab(con, settings, situations):
    sid = rp.start(con, "Lan", "cafe_order", settings, situations)
    t1, t2 = "I want two cake.", "The cake are good and I pay by card."
    for text, found in ((t1, [edit(t1, "cake", "cakes", "K13")]), (t2, [edit(t2, "are", "is", "K4")])):
        rp.take_turn(con, "Lan", sid, text, find_errors=lambda t, f=found: f, llm=FakeLLM(), side_answer=None,
                     settings=settings, situations=situations)
    summary = rp.end(con, "Lan", sid, situations)
    assert summary["turns"] == 2 and summary["total_errors"] == 2
    assert [(e["kc"], e["count"]) for e in summary["errors"]] == [("K4", 1), ("K13", 1)]
    used = {v["word"]: v["used"] for v in summary["vocab"]}
    assert used["cake"] and used["card"] and not used["menu"]
    s = rp.get(con, "Lan", sid)
    assert s["status"] == "done" and s["summary"] == summary
    with pytest.raises(rp.RoleplayError):
        rp.take_turn(con, "Lan", sid, "Bye.", find_errors=lambda t: [], llm=FakeLLM(), side_answer=None,
                     settings=settings, situations=situations)


def test_error_without_sentence_index_still_corrected(con, settings, situations):
    sid = rp.start(con, "Lan", "cafe_order", settings, situations)
    text = "I want two cake."
    e = {k: v for k, v in edit(text, "cake", "cakes", "K13").items() if k != "sentence"}
    new = rp.take_turn(con, "Lan", sid, text, find_errors=lambda t: [e], llm=FakeLLM(), side_answer=None,
                       settings=settings, situations=situations)
    assert new[0]["errors"][0]["sentence_fixed"] == "I want two cakes."


def test_other_user_cannot_read_session(con, settings, situations):
    sid = rp.start(con, "Lan", "cafe_order", settings, situations)
    assert rp.get(con, "Minh", sid) is None


def test_unknown_situation(con, settings, situations):
    with pytest.raises(rp.RoleplayError):
        rp.start(con, "Lan", "moon_base", settings, situations)


def test_turn_limit(con, settings, situations):
    s = {**settings, "roleplay": {**settings["roleplay"], "max_turns": 1}}
    sid = rp.start(con, "Lan", "cafe_order", s, situations)
    rp.take_turn(con, "Lan", sid, "A tea.", find_errors=lambda t: [], llm=FakeLLM(), side_answer=None, settings=s,
                 situations=situations)
    with pytest.raises(rp.RoleplayError):
        rp.take_turn(con, "Lan", sid, "And a cake.", find_errors=lambda t: [], llm=FakeLLM(), side_answer=None,
                     settings=s, situations=situations)


def test_error_log_gets_all_three_sources(con, settings, situations):
    """Sổ lỗi nhận lỗi qua luồng thật của cả ba nguồn: bài viết, bài làm sai, hội thoại đóng vai."""
    from personal_helpers import add_ex, diagnose
    from src.bkt.store import submit_attempt
    from src.personal.errors import list_errors

    essay = "She go to school every day."
    eid, _ = diagnose(con, user="Lan", text=essay, init=False,
                      diag={"edits": [edit(essay, "go", "goes", "K4", "R:VERB:SVA")]})
    submit_attempt(con, "Lan", add_ex(con), "She going to school.", kind="drill")
    sid = rp.start(con, "Lan", "cafe_order", settings, situations)
    text = "I want a iced coffee."
    rp.take_turn(con, "Lan", sid, text, find_errors=lambda t: [edit(t, "a", "an", "K5", "R:DET")], llm=FakeLLM(),
                 side_answer=None, settings=settings, situations=situations)

    by_source = {i["source"]: i for i in list_errors(con, "Lan")}
    assert set(by_source) == {"essay", "exercise", "conversation"}
    assert by_source["essay"]["link"] == f"/essays/{eid}"
    talk = by_source["conversation"]
    assert (talk["kc"], talk["original"], talk["correction"]) == ("K5", text, "I want an iced coffee.")
    assert talk["link"] == f"/talk/{sid}"


# --- lời đóng vai không hỏi ngược lại đúng câu người học vừa hỏi ----------------------------------
def test_drop_echo_removes_returned_question(settings):
    th = float(settings["roleplay"]["echo_similarity"])
    learner = "Yes, I heard. What do you think about it?"
    reply = "I think it's a good step, but maybe too strict. What do you think about that?"
    assert rp.drop_echo(reply, learner, th) == "I think it's a good step, but maybe too strict."


def test_drop_echo_keeps_different_question_and_confirmation(settings):
    th = float(settings["roleplay"]["echo_similarity"])
    learner = "I want one ice coffee and a chocolate cake please."
    reply = "One ice coffee and one chocolate cake? Hot or iced?"
    assert rp.drop_echo(reply, learner, th) == reply
    assert rp.drop_echo("Great! What time would you like?", "Do you want to go to the cafe?", th) == \
        "Great! What time would you like?"


def test_drop_echo_never_empties_reply(settings):
    th = float(settings["roleplay"]["echo_similarity"])
    assert rp.drop_echo("What do you think?", "What do you think?", th) == "What do you think?"


def test_take_turn_drops_echoed_question(con, settings, situations):
    sid = rp.start(con, "Lan", "campus_plastic", settings, situations)
    llm = FakeLLM(["I like it. What do you think about it?"])
    new = rp.take_turn(con, "Lan", sid, "What do you think about it?", find_errors=lambda t: [], llm=llm,
                       side_answer=None, settings=settings, situations=situations)
    assert new[1]["text"] == "I like it."


def test_role_prompt_forbids_echo_and_answering_for_learner(situations, settings):
    system = rp.role_messages(situations["cafe_order"], [], settings)[0]["content"]
    assert "do not ask the same question back" in system and "Never answer for the learner" in system


def test_drop_self_answer_removes_bare_reply_after_own_question():
    assert rp.drop_self_answer("One ice coffee and one chocolate cake? Yes, please. Is that right?") == \
        "One ice coffee and one chocolate cake? Is that right?"
    assert rp.drop_self_answer("Anything else? No, thanks.") == "Anything else?"


def test_drop_self_answer_keeps_answer_to_learner():
    assert rp.drop_self_answer("Yes, please. Here is your coffee.") == "Yes, please. Here is your coffee."
    assert rp.drop_self_answer("Is it far? Yes, about ten minutes on foot.") == \
        "Is it far? Yes, about ten minutes on foot."
