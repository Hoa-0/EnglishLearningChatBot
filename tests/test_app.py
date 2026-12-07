"""Test giao diện Streamlit bằng AppTest: DB tạm (TLCN_DB) và bộ chấm giả, không cần mô hình."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import config
from src.config import load_criteria, load_edges, load_kcs
from src.db import connect, create_schema, load_graph
from src.scoring import model as scoring

APP = str(ROOT / "app" / "app.py")
CRIT = load_criteria()
KCS = [k["code"] for k in load_kcs()]
FIRST = dict(zip(CRIT, [3.5, 3.5, 3.5, 3.5, 2.5, 3.5]))      # grammar < 3 -> K3, K4, K5
SECOND = dict(zip(CRIT, [3.5, 3.5, 3.5, 3.5, 2.9, 3.5]))
ESSAY = " ".join(["word"] * 160)


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "app.db"
    con = connect(path)
    create_schema(con)
    load_graph(con, load_kcs(), load_edges())
    rows = [(k, "fix", f"wrong {k} {i}", None, json.dumps(f"Right {k} {i}."), (0.2, 0.5, 0.8)[i % 3],
             json.dumps({"corpus": "wi", "essay_id": f"e{i}"})) for k in KCS for i in range(30)]
    con.executemany("INSERT INTO exercise(kc,type,prompt,options,answer,difficulty,source) VALUES (?,?,?,?,?,?,?)",
                    rows)
    con.commit()
    con.close()
    monkeypatch.setenv("TLCN_DB", str(path))
    monkeypatch.setattr(config, "load_env", lambda *a, **k: {})      # không đọc .env thật (URL máy phục vụ)
    monkeypatch.delenv("TLCN_SERVE_URL", raising=False)
    outputs = iter([FIRST, SECOND])
    fake = SimpleNamespace(score=lambda text: dict(next(outputs)), goal_thresholds={c: 3.0 for c in CRIT})
    monkeypatch.setattr(scoring, "get_scorer", lambda: fake)
    return path


def app(user="u"):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["user"] = user
    return at.run()


def button(at, label):
    return next(b for b in at.button if b.label.startswith(label))


def texts(at):
    return " ".join(m.value for m in at.markdown) + " " + " ".join(c.value for c in at.caption)


def chat_texts(at):
    return " ".join(m.value for cm in at.chat_message for m in cm.markdown)


def start_path(at):
    at.text_area[0].set_value(ESSAY).run()
    button(at, "Nộp bài").click().run()
    button(at, "Bắt đầu lộ trình").click().run()
    return at


def test_missing_db_file_shows_error_and_is_not_created(tmp_path, monkeypatch):
    missing = tmp_path / "nope.db"
    monkeypatch.setenv("TLCN_DB", str(missing))
    at = app()
    assert not at.exception
    assert any("Không tìm thấy DB" in e.value for e in at.error)
    assert not missing.exists()                                   # không tự tạo DB rỗng


def test_db_without_kc_or_exercises_shows_setup_instructions(tmp_path, monkeypatch):
    path = tmp_path / "empty.db"
    con = connect(path)
    create_schema(con)
    con.close()
    monkeypatch.setenv("TLCN_DB", str(path))
    at = app()
    assert not at.exception
    msg = " ".join(e.value for e in at.error)
    assert "init_db.py" in msg and "load_bank.py" in msg
    assert not at.text_area                                        # không cho viết bài khi DB chưa sẵn sàng


def test_sidebar_shows_db_path(db):
    at = app()
    assert any(str(db) in c.value for c in at.sidebar.caption)


def test_no_errors_on_any_page_for_new_user(db):
    at = app()
    for page in ["1. Viết bài", "2. Chẩn đoán", "3. Lộ trình", "4. Viết lại", "Nguồn"]:
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, page


def test_submit_blocked_under_150_words(db):
    at = app()
    at.text_area[0].set_value("too short").run()
    assert button(at, "Nộp bài").disabled
    at.text_area[0].set_value(ESSAY).run()
    assert not button(at, "Nộp bài").disabled


def test_full_loop_write_diagnose_path_rewrite(db):
    at = app()
    at.text_area[0].set_value(ESSAY).run()
    button(at, "Nộp bài").click().run()
    assert not at.exception
    assert at.sidebar.radio[0].value == "2. Chẩn đoán"                     # tự sang trang chẩn đoán
    assert "Tiêu chí mục tiêu** (điểm dưới 3.0): Ngữ pháp" in texts(at)       # mục tiêu kèm lý do
    assert at.dataframe                                                     # bảng mastery 12 KC
    button(at, "Bắt đầu lộ trình").click().run()

    con = connect(db)
    for _ in range(12):
        if not any(b.label == "Nộp đáp án" for b in at.button):
            break
        assert "Nguồn:" in texts(at)                                          # mọi bài đều hiện nguồn
        pending = con.execute("SELECT pending_exercise_id FROM path").fetchone()[0]
        key = json.loads(con.execute("SELECT answer FROM exercise WHERE id = ?", (pending,)).fetchone()[0])
        at.text_input[0].set_value(key).run()
        button(at, "Nộp đáp án").click().run()
        assert not at.exception
        assert "Đúng" in " ".join(s.value for s in at.success)
        assert f"Đáp án đúng:** {key}" in texts(at)                         # khung kết quả: đáp án đúng
        assert f"Câu trả lời của bạn:** {key}" in texts(at)
        assert not any(b.label == "Nộp đáp án" for b in at.button)          # chưa sang bài mới khi chưa bấm
        next_btn = next(b for b in at.button if b.label in ("Câu tiếp theo →", "Xem tổng kết lộ trình"))
        next_btn.click().run()
        assert not at.exception
    assert con.execute("SELECT status FROM path").fetchone()[0] == "done"
    assert "Đã xong lộ trình" in " ".join(i.value for i in at.info)

    at.sidebar.radio[0].set_value("4. Viết lại").run()
    at.text_area[0].set_value(ESSAY).run()
    button(at, "Nộp bài").click().run()
    assert not at.exception
    assert at.metric[0].value == "+0.160"                                    # (2.9 − 2.5) / (5 − 2.5)
    assert con.execute("SELECT COUNT(*) FROM essay WHERE round = 2").fetchone()[0] == 1


def test_reload_mid_path_shows_same_pending_exercise(db):
    at = app()
    at.text_area[0].set_value(ESSAY).run()
    button(at, "Nộp bài").click().run()
    button(at, "Bắt đầu lộ trình").click().run()
    at.text_input[0].set_value("a wrong answer").run()
    button(at, "Nộp đáp án").click().run()
    con = connect(db)
    pending = con.execute("SELECT pending_exercise_id FROM path").fetchone()[0]
    prompt = con.execute("SELECT prompt FROM exercise WHERE id = ?", (pending,)).fetchone()[0]

    again = app()                                                            # "tải lại trang": phiên mới
    assert not again.exception
    assert again.sidebar.radio[0].value == "3. Lộ trình"
    assert "Chưa đúng" in " ".join(e.value for e in again.error)             # vẫn ở khung kết quả bài trước
    assert "Đáp án đúng" in chat_texts(again)                                # giải thích tự động khi sai
    button(again, "Câu tiếp theo").click().run()
    assert not again.exception
    assert prompt in texts(again)                                            # bài kế tiếp đúng bài đang chờ
    assert app().text_input[0].value == prompt                               # tải lại lần nữa: vẫn bài đó


# --- MR6: gợi ý, câu hỏi gợi ý, trợ lý chỉ đọc --------------------------------------------------
def test_hint_shows_in_chat_and_halves_mastery_update(db):
    at = start_path(app())
    con = connect(db)
    pending, kc = con.execute("SELECT pending_exercise_id, pending_kc FROM path").fetchone()
    key = json.loads(con.execute("SELECT answer FROM exercise WHERE id = ?", (pending,)).fetchone()[0])
    button(at, "💡 Gợi ý").click().run()
    assert not at.exception
    assert "Bài này luyện" in chat_texts(at)
    assert key not in chat_texts(at)                                         # gợi ý không lộ đáp án
    assert button(at, "💡 Đã dùng gợi ý").disabled
    assert not at.chat_input                                                 # chưa nộp: không hỏi tự do
    at.text_input[0].set_value(key).run()
    button(at, "Nộp đáp án").click().run()
    hinted, before, after = con.execute("SELECT hinted, mastery_before, mastery_after FROM attempt").fetchone()
    from src.bkt.model import bkt_update
    from src.config import load_settings
    cfg = load_settings()
    full = bkt_update(before, True, "fix", cfg["bkt"])
    assert hinted == 1
    assert after == pytest.approx(before + cfg["chat"]["hint_weight"] * (full - before))


def test_suggested_question_answers_without_changing_mastery(db):
    at = start_path(app())
    at.text_input[0].set_value("a wrong answer").run()
    button(at, "Nộp đáp án").click().run()
    con = connect(db)
    snapshot = lambda: (con.execute("SELECT kc, p FROM mastery ORDER BY kc").fetchall(),  # noqa: E731
                        con.execute("SELECT state, pending_exercise_id FROM path").fetchall(),
                        con.execute("SELECT COUNT(*) FROM attempt").fetchone()[0])
    before = [list(map(tuple, x)) if isinstance(x, list) else x for x in snapshot()]
    n0 = con.execute("SELECT COUNT(*) FROM chat").fetchone()[0]
    button(at, "Vì sao tôi được giao bài này").click().run()
    assert not at.exception
    assert "D-Agent chọn bài có độ khó" in chat_texts(at)
    at.chat_input[0].set_value("Giải thích thêm giúp tôi").run()               # hỏi tự do (không có máy phục vụ)
    assert "Chưa kết nối máy phục vụ" in chat_texts(at)
    assert con.execute("SELECT COUNT(*) FROM chat").fetchone()[0] == n0 + 4
    after = [list(map(tuple, x)) if isinstance(x, list) else x for x in snapshot()]
    assert after == before                                                   # mastery, lộ trình, attempt không đổi


def test_diagnose_page_chat_suggestions(db):
    at = app()
    at.text_area[0].set_value(ESSAY).run()
    button(at, "Nộp bài").click().run()
    button(at, "Vì sao các tiêu chí này").click().run()
    assert not at.exception
    assert "Ngữ pháp (2.50)" in chat_texts(at)
