import json

import pytest

from src.chat.context import build_learning_context
from src.chat.safety import answer_leaks
from src.chat.store import (
    create_chat_session, get_chat_messages, list_chat_sessions, save_chat_message,
)
from src.config import load_edges, load_kcs
from src.db import connect, create_schema, load_graph


@pytest.fixture
def tutor_db(tmp_path):
    con = connect(tmp_path / "chat.db")
    create_schema(con)
    load_graph(con, load_kcs(), load_edges())
    cur = con.execute(
        "INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,cefr,source) "
        "VALUES (?,?,?,?,?,?,?,?)",
        ("K4", "fill", "She ___ to school every day.", None, json.dumps("goes"),
         0.3, "A1", json.dumps({"corpus": "test"})),
    )
    exercise_id = cur.lastrowid
    con.execute(
        "INSERT INTO path(id,user_id,status,step,k,seed,state,pending_exercise_id,pending_kc,pending_agent) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("u-1", "u", "active", 0, 10, 0, "{}", exercise_id, "K4", "P"),
    )
    con.commit()
    yield con, exercise_id
    con.close()


def test_hint_context_does_not_include_pending_answer(tutor_db):
    con, _ = tutor_db
    context = build_learning_context(con, "u", intent="hint")
    assert context["current_exercise"]["prompt"] == "She ___ to school every day."
    assert "answer" not in context["current_exercise"]
    assert "goes" not in json.dumps(context, ensure_ascii=False)


def test_explain_context_includes_key_only_for_completed_attempt(tutor_db):
    con, exercise_id = tutor_db
    con.execute(
        "INSERT INTO attempt(user_id,exercise_id,answer,correct,step) VALUES (?,?,?,?,?)",
        ("u", exercise_id, json.dumps("go"), 0, 1),
    )
    con.commit()
    hint_context = build_learning_context(con, "u", intent="hint")
    explain_context = build_learning_context(con, "u", intent="explain")
    assert "answer_key" not in hint_context["last_attempt"]
    assert explain_context["last_attempt"]["answer_key"] == "goes"
    assert explain_context["last_attempt"]["learner_answer"] == "go"


def test_chat_sessions_persist_multiple_turns_and_title(tutor_db):
    con, _ = tutor_db
    session_id = create_chat_session(con, "u")
    save_chat_message(con, "u", session_id, "user", "Why is she go incorrect?", intent="question")
    save_chat_message(con, "u", session_id, "assistant", "Because the subject is third-person singular.",
                      intent="question", source="qwen-base")
    messages = get_chat_messages(con, "u", session_id)
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert list_chat_sessions(con, "u")[0]["title"] == "Why is she go incorrect?"


def test_chat_session_is_private_to_its_user(tutor_db):
    con, _ = tutor_db
    session_id = create_chat_session(con, "u")
    with pytest.raises(ValueError):
        get_chat_messages(con, "another-user", session_id)


def test_answer_leak_guard_matches_short_and_full_answers():
    assert answer_leaks("The correct word is goes.", "goes")
    assert answer_leaks("The corrected sentence is she goes to school.", "She goes to school.")
    assert not answer_leaks("Please go ahead and check the sentence.", "goes")


def test_latest_diagnosis_remains_available_after_rewrite(tutor_db):
    con, _ = tutor_db
    score_columns = "cohesion,syntax,vocabulary,phraseology,grammar,conventions"
    values = (3.0, 3.1, 3.2, 3.3, 2.8, 3.4)
    with con:
        first = con.execute(
            f"INSERT INTO essay(user_id,round,prompt,text,word_count,{score_columns}) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("u", 1, "First essay", "I has a book.", 4, *values),
        ).lastrowid
        con.execute(
            f"INSERT INTO essay(user_id,round,prompt,text,word_count,{score_columns}) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("u", 2, "Rewrite", "I have a book.", 4, *values),
        )
        con.execute(
            "INSERT INTO essay_diag(essay_id,data) VALUES (?,?)",
            (first, json.dumps({
                "counts": {"K4": 1}, "n_words": 4,
                "edits": [{"sentence": 0, "kc": "K4", "type": "VERB:SVA",
                           "orig": "has", "correction": "have"}],
            })),
        )
    context = build_learning_context(con, "u", intent="explain")
    assert context["latest_essay"]["round"] == 2
    assert context["diagnosis"]["error_counts_by_kc"] == {"K4": 1}
    assert context["diagnosis"]["errors"][0]["correction"] == "have"
