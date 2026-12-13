"""Đồng bộ phiên hội thoại đang mở và giá trị widget chọn lịch sử trong Streamlit."""


def activate_chat_session(session_state, user_id: str, session_id: str) -> None:
    """Đặt cả phiên logic lẫn selectbox về cùng một session trước khi widget được dựng."""
    session_state[f"tutor_session_id_{user_id}"] = session_id
    session_state[f"tutor_history_{user_id}"] = session_id
