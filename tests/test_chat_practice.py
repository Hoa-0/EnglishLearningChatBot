import json

import pytest

from src.chat.practice import (
    clear_active_practice,
    get_active_practice,
    has_single_correct_option,
    pick_practice_exercise,
    set_active_practice,
)
from src.db import connect, create_schema


@pytest.fixture
def practice_db(tmp_path):
    con = connect(tmp_path / "practice.db")
    create_schema(con)
    con.execute(
        "INSERT INTO kc(code,name,criterion,cefr,description) VALUES (?,?,?,?,?)",
        ("K4", "Hòa hợp chủ-vị", "grammar", "A1", "Chủ ngữ và động từ phải hòa hợp."),
    )
    con.execute(
        "INSERT INTO chat_session(id,user_id,title) VALUES (?,?,?)",
        ("session-1", "u1", "Luyện tập"),
    )
    # Câu mơ hồ: hai lựa chọn giống nhau và đều khớp đáp án -> phải bị bỏ qua.
    con.execute(
        "INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,cefr,source) "
        "VALUES (?,?,?,?,?,?,?,?)",
        ("K4", "mcq4", "Choose the correct sentence.",
         json.dumps(["She goes to school.", "She goes to school.", "She go school.", "She going to school."]),
         json.dumps("She goes to school."), 0.5, "A1", json.dumps({"corpus": "test"})),
    )
    # Câu có đúng một phương án đúng.
    good_id = con.execute(
        "INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,cefr,source) "
        "VALUES (?,?,?,?,?,?,?,?)",
        ("K4", "mcq4", "Choose the correct sentence.",
         json.dumps(["She go to school.", "She goes to school.", "She going school.", "She go school."]),
         json.dumps("She goes to school."), 0.55, "A1", json.dumps({"corpus": "test"})),
    ).lastrowid
    con.commit()
    yield con, good_id
    con.close()


def test_picker_skips_ambiguous_multiple_choice(practice_db):
    con, good_id = practice_db
    exercise = pick_practice_exercise(con, "u1", [{"kc": "K4", "mastery": 0.5}])
    assert exercise["id"] == good_id
    assert has_single_correct_option(exercise)


def test_picker_prioritizes_first_weakest_kc(practice_db):
    con, good_id = practice_db
    con.execute(
        "INSERT INTO kc(code,name,criterion,cefr,description) VALUES (?,?,?,?,?)",
        ("K3", "Thì động từ", "grammar", "A1", "Thì động từ."),
    )
    other_id = con.execute(
        "INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,cefr,source) "
        "VALUES (?,?,?,?,?,?,?,?)",
        ("K3", "fill", "She ___ to school.", None, json.dumps("goes"),
         0.4, "A1", json.dumps({"corpus": "test"})),
    ).lastrowid
    con.commit()
    exercise = pick_practice_exercise(
        con, "u1", [{"kc": "K3", "mastery": 0.4}, {"kc": "K4", "mastery": 0.5}]
    )
    assert exercise["id"] == other_id


def test_active_practice_persists_per_chat_session(practice_db):
    con, good_id = practice_db
    set_active_practice(con, "u1", "session-1", good_id)
    assert get_active_practice(con, "u1", "session-1")["id"] == good_id
    clear_active_practice(con, "u1", "session-1")
    assert get_active_practice(con, "u1", "session-1") is None


def test_cannot_set_practice_for_another_users_session(practice_db):
    con, good_id = practice_db
    with pytest.raises(ValueError):
        set_active_practice(con, "other-user", "session-1", good_id)
