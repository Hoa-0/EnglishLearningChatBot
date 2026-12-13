from src.chat.session_state import activate_chat_session


def test_new_chat_activation_updates_active_session_and_history_selector():
    state = {
        "tutor_session_id_Hoa": "old-session",
        "tutor_history_Hoa": "old-session",
    }

    activate_chat_session(state, "Hoa", "new-session")

    assert state["tutor_session_id_Hoa"] == "new-session"
    assert state["tutor_history_Hoa"] == "new-session"


def test_switching_chat_updates_both_session_keys():
    state = {}
    activate_chat_session(state, "Hoa", "selected-session")
    assert state == {
        "tutor_session_id_Hoa": "selected-session",
        "tutor_history_Hoa": "selected-session",
    }
