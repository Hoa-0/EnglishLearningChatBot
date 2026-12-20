"""Mục tiêu giao tiếp (P6 phần 4): việc nhỏ của mỗi tình huống, Qwen chấm cuối phiên có bằng chứng là lượt người học,
mức thành thạo Giao tiếp theo cấp (BKT), không đụng mastery các KC viết."""
import json

import pytest
import yaml

from src.chat import roleplay as rp
from src.chat import talk_goals as tg
from src.config import load_edges, load_kcs, load_settings
from src.db import connect, create_schema, load_graph


@pytest.fixture
def con(tmp_path):
    c = connect(tmp_path / "tg.db")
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


def reply(*items):
    return json.dumps([{"task": t, "done": d, "line": ln} for t, d, ln in items])


class Judge:
    """LLM giả cho bước chấm: trả lần lượt `replies`, ghi lại lời nhắc."""

    def __init__(self, *replies, fail=False):
        self.replies, self.fail, self.calls = list(replies), fail, []

    def __call__(self, messages, max_new_tokens=100):
        self.calls.append(messages)
        if self.fail:
            raise RuntimeError("máy tắt")
        return self.replies.pop(0)


def talk(con, settings, situations, *texts, sit="cafe_order"):
    sid = rp.start(con, "Lan", sit, settings, situations)
    for t in texts:
        rp.take_turn(con, "Lan", sid, t, find_errors=lambda x: [], llm=lambda m, max_new_tokens=0: "Sure!",
                     side_answer=lambda q, s: ("Đáp.", "llm"), settings=settings, situations=situations)
    return sid


def judge_fn(llm, settings):
    return lambda situation, turns: tg.judge(llm, situation, turns, settings)


# --- dữ liệu ---------------------------------------------------------------------------------------------------------
def test_every_situation_has_goals_with_phrases(situations):
    for s in situations.values():
        assert 2 <= len(s["goals"]) <= 4
        assert len({g["id"] for g in s["goals"]}) == len(s["goals"])
        for g in s["goals"]:
            assert g["vi"] and g["en"] and 2 <= len(g["phrases"]) <= 3


@pytest.mark.parametrize("bad", [
    [],                                                                            # thiếu việc
    [{"id": "a", "vi": "x", "en": "y", "phrases": ["p", "q"]}],                    # chỉ một việc
    [{"id": "a", "vi": "x", "en": "y", "phrases": ["p", "q"]}] * 2,                # trùng id
    [{"id": "a", "vi": "x", "en": "y", "phrases": ["p"]},
     {"id": "b", "vi": "x", "en": "y", "phrases": ["p", "q"]}],                    # một cụm từ
    [{"id": "a", "vi": "x", "phrases": ["p", "q"]},
     {"id": "b", "vi": "x", "en": "y", "phrases": ["p", "q"]}],                    # thiếu en
])
def test_load_situations_rejects_bad_goals(settings, tmp_path, bad):
    from src.config import ROOT
    data = yaml.safe_load((ROOT / settings["roleplay"]["situations_file"]).read_text(encoding="utf-8"))
    data["situations"][0]["goals"] = bad
    p = tmp_path / "s.yaml"
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ValueError):
        rp.load_situations(settings, p)


# --- lời nhắc và đọc kết quả chấm ------------------------------------------------------------------------------------
def test_judge_messages_number_only_learner_lines(con, settings, situations):
    sid = talk(con, settings, situations, "A latte and a cake, please.", "Bánh này tiếng Anh là gì?", "How much?")
    s = rp.get(con, "Lan", sid)
    msgs, lines = tg.judge_messages(situations["cafe_order"], s["turns"])
    assert lines == ["A latte and a cake, please.", "How much?"]            # bỏ câu hỏi phụ
    text = msgs[-1]["content"]
    assert "L1: A latte and a cake, please." in text and "L2: How much?" in text
    assert "Partner: Hi! Welcome to Green Leaf Café." in text and "Bánh" not in text
    assert "1. Order a drink and a cake" in text and "3. Say how they will pay" in text


def test_parse_judgement_needs_valid_line_for_done():
    got = tg.parse_judgement(reply((1, True, 1), (2, True, 7), (3, False, None)), 3, 2)
    assert got == [{"achieved": True, "line": 1}, {"achieved": False, "line": None},
                   {"achieved": False, "line": None}]


def test_parse_judgement_accepts_wrapped_json_and_L_prefix():
    raw = "Here is my answer:\n```json\n" + json.dumps(
        [{"task": 2, "done": False, "line": None}, {"task": 1, "done": True, "line": "L2"}]) + "\n```"
    assert tg.parse_judgement(raw, 2, 2) == [{"achieved": True, "line": 2}, {"achieved": False, "line": None}]


@pytest.mark.parametrize("raw", ["no json here", "[]", json.dumps([{"task": 1, "done": True, "line": 1}]),
                                 json.dumps([{"task": 1, "done": "yes", "line": 1}, {"task": 2, "done": False}]),
                                 json.dumps({"task": 1})])
def test_parse_judgement_rejects_incomplete(raw):
    assert tg.parse_judgement(raw, 2, 3) is None


def test_judge_retries_once_with_error_then_returns_evidence(con, settings, situations):
    sid = talk(con, settings, situations, "Could I have a tea and a cake?", "How much is it?")
    llm = Judge("garbage", reply((1, True, 1), (2, True, 2), (3, False, None)))
    got = tg.judge(llm, situations["cafe_order"], rp.get(con, "Lan", sid)["turns"], settings)
    assert len(llm.calls) == 2 and "garbage" in llm.calls[1][-2]["content"]
    assert [(g["id"], g["achieved"], g["evidence"]) for g in got] == [
        ("order", True, "Could I have a tea and a cake?"), ("price", True, "How much is it?"), ("pay", False, None)]


def test_judge_gives_up_after_two_bad_replies(con, settings, situations):
    sid = talk(con, settings, situations, "Tea, please.")
    with pytest.raises(tg.JudgeError):
        tg.judge(Judge("bad", "still bad"), situations["cafe_order"], rp.get(con, "Lan", sid)["turns"], settings)


# --- kết thúc phiên: chấm, mức Giao tiếp ------------------------------------------------------------------------------
def test_end_judges_goals_and_updates_talk_mastery_only(con, settings, situations):
    kc_before = con.execute("SELECT kc, p FROM mastery ORDER BY kc").fetchall()
    sid = talk(con, settings, situations, "Could I have a tea and a cake?", "How much is it?")
    llm = Judge(reply((1, True, 1), (2, True, 2), (3, False, None)))
    summary = rp.end(con, "Lan", sid, situations, judge=judge_fn(llm, settings), settings=settings)
    assert [g["achieved"] for g in summary["goals"]] == [True, True, False]
    m = summary["talk_mastery"]
    assert m["level"] == "A2" and m["before"] == pytest.approx(settings["roleplay"]["init_mastery"])
    assert m["after"] == pytest.approx(tg.talk_mastery(con, "Lan", settings)["A2"])
    from src.bkt.model import bkt_update
    params = {**settings["bkt"], "guess": {"talk": settings["roleplay"]["session_guess"]}}
    assert m["after"] == pytest.approx(bkt_update(m["before"], False, "talk", params))   # chưa đủ 3/3 việc
    assert con.execute("SELECT kc, p FROM mastery ORDER BY kc").fetchall() == kc_before
    rows = con.execute("SELECT goal_id, achieved, line FROM talk_goal_result WHERE session_id = ? ORDER BY id",
                       (sid,)).fetchall()
    assert [tuple(r) for r in rows] == [("order", 1, 1), ("price", 1, 2), ("pay", 0, None)]
    assert rp.get(con, "Lan", sid)["summary"] == summary


def test_end_twice_does_not_judge_or_update_again(con, settings, situations):
    sid = talk(con, settings, situations, "Tea, please.")
    llm = Judge(reply((1, True, 1), (2, False, None), (3, False, None)))
    first = rp.end(con, "Lan", sid, situations, judge=judge_fn(llm, settings), settings=settings)
    again = rp.end(con, "Lan", sid, situations, judge=judge_fn(Judge(fail=True), settings), settings=settings)
    assert again == first
    assert con.execute("SELECT COUNT(*) FROM talk_goal_result").fetchone()[0] == 3


def test_end_without_english_turns_skips_judging(con, settings, situations):
    sid = talk(con, settings, situations, "Bánh này tiếng Anh là gì?")
    llm = Judge(fail=True)
    summary = rp.end(con, "Lan", sid, situations, judge=judge_fn(llm, settings), settings=settings)
    assert llm.calls == [] and summary["goals"] is None and summary["talk_mastery"] is None
    assert con.execute("SELECT COUNT(*) FROM talk_mastery").fetchone()[0] == 0
    assert rp.get(con, "Lan", sid)["status"] == "done"


def test_end_keeps_session_open_when_judge_fails(con, settings, situations):
    sid = talk(con, settings, situations, "Tea, please.")
    with pytest.raises(rp.RoleplayError):
        rp.end(con, "Lan", sid, situations, judge=judge_fn(Judge(fail=True), settings), settings=settings)
    with pytest.raises(rp.RoleplayError):
        rp.end(con, "Lan", sid, situations, judge=judge_fn(Judge("bad", "bad"), settings), settings=settings)
    assert rp.get(con, "Lan", sid)["status"] == "active"
    assert con.execute("SELECT COUNT(*) FROM talk_mastery").fetchone()[0] == 0


def test_talk_mastery_per_level_defaults(con, settings):
    init = settings["roleplay"]["init_mastery"]
    assert tg.talk_mastery(con, "Lan", settings) == {"A2": init, "B1": init, "B2": init}


def test_purge_removes_talk_and_roleplay_rows(con, settings, situations):
    from scripts.purge_users import purge
    for user in ("Lan", "Minh"):
        sid = rp.start(con, user, "cafe_order", settings, situations)
        rp.take_turn(con, user, sid, "Tea, please.", find_errors=lambda x: [], llm=lambda m, max_new_tokens=0: "Ok!",
                     side_answer=None, settings=settings, situations=situations)
        rp.end(con, user, sid, situations, settings=settings,
               judge=judge_fn(Judge(reply((1, True, 1), (2, False, None), (3, False, None))), settings))
    purge(con, ["Lan"])
    for t in ("talk_goal_result", "talk_mastery", "roleplay_session"):
        assert {r[0] for r in con.execute(f"SELECT user_id FROM {t}")} == {"Minh"}
    left = con.execute("SELECT DISTINCT s.user_id FROM roleplay_turn t JOIN roleplay_session s "
                       "ON s.id = t.session_id").fetchall()
    assert [r[0] for r in left] == ["Minh"]
    assert con.execute("SELECT COUNT(*) FROM roleplay_turn WHERE session_id NOT IN "
                       "(SELECT id FROM roleplay_session)").fetchone()[0] == 0


# --- sửa sau đánh giá (người dùng chọn 2026-12-20) --------------------------------------------------------------------
@pytest.mark.parametrize("line", ["No problem.", "OK, thank you.", "Thank you very much!", "Hmm, maybe.", "Yes.",
                                  "Yes, OK.", "Sure, thanks!"])
def test_bare_acknowledgement_is_not_evidence(line):
    assert tg.is_bare_ack(line)


@pytest.mark.parametrize("line", ["Yes, I take the L.", "I pay by card.", "No, I don't like horror films.",
                                  "OK, let's meet at 7."])
def test_real_lines_are_evidence(line):
    assert not tg.is_bare_ack(line)


def test_judge_rejects_bare_ack_as_evidence(con, settings, situations):
    sid = talk(con, settings, situations, "A tea and a cake, please.", "OK, thank you.")
    llm = Judge(reply((1, True, 1), (2, True, 2), (3, False, None)))
    got = tg.judge(llm, situations["cafe_order"], rp.get(con, "Lan", sid)["turns"], settings)
    assert [(g["achieved"], g["line"], g["evidence"]) for g in got] == [
        (True, 1, "A tea and a cake, please."), (False, None, None), (False, None, None)]


def test_one_session_is_one_mastery_step(con, settings, situations):
    from src.bkt.model import bkt_update
    params = {**settings["bkt"], "guess": {"talk": settings["roleplay"]["session_guess"]}}
    expect = settings["roleplay"]["init_mastery"]
    for _ in range(2):
        sid = talk(con, settings, situations, "Could I have a tea and a cake?", "How much is it?", "By card, please.")
        llm = Judge(reply((1, True, 1), (2, True, 2), (3, True, 3)))
        m = rp.end(con, "Lan", sid, situations, judge=judge_fn(llm, settings), settings=settings)["talk_mastery"]
        assert m["before"] == pytest.approx(expect)
        expect = bkt_update(expect, True, "talk", params)
        assert m["after"] == pytest.approx(expect)
    assert expect < 0.9                                             # hai phiên tốt chưa thành "vững"
    rows = con.execute("SELECT mastery_before, mastery_after FROM talk_goal_result WHERE session_id = ?",
                       (sid,)).fetchall()
    assert len({tuple(r) for r in rows}) == 1 and rows[0][1] == pytest.approx(expect)


# --- sửa sau review cuối ---------------------------------------------------------------------------------------------
def test_end_racing_another_end_records_once(con, settings, situations, tmp_path):
    """Hai yêu cầu kết thúc chồng nhau: yêu cầu thứ hai đóng phiên trong lúc yêu cầu đầu đang chấm → chỉ ghi một lần."""
    sid = talk(con, settings, situations, "Could I have a tea and a cake?", "How much is it?")
    other = connect(tmp_path / "tg.db")
    good = reply((1, True, 1), (2, True, 2), (3, False, None))

    def racing(situation, turns):
        rp.end(other, "Lan", sid, situations, settings=settings, judge=judge_fn(Judge(good), settings))
        return tg.judge(Judge(good), situation, turns, settings)

    first = rp.end(con, "Lan", sid, situations, judge=racing, settings=settings)
    other.close()
    assert con.execute("SELECT COUNT(*) FROM talk_goal_result").fetchone()[0] == 3
    assert first == rp.get(con, "Lan", sid)["summary"]
    m = tg.talk_mastery(con, "Lan", settings)["A2"]
    assert first["talk_mastery"]["after"] == pytest.approx(m)


@pytest.mark.parametrize("line", ["9 am, please.", "2, please.", "OK, 7 o'clock."])
def test_numbers_are_content(line):
    assert not tg.is_bare_ack(line)
