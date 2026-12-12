"""Test giao diện Streamlit bằng AppTest: DB tạm (TLCN_DB) và bộ chấm giả, không cần mô hình."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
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
    for page in ["1. Viết bài", "2. Chẩn đoán", "3. Lộ trình", "4. Viết lại", "5. Gia sư AI", "Nguồn"]:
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
        if not any(b.label == "Nộp bài tập" for b in at.button):
            break
        assert "Nguồn:" in texts(at)                                          # mọi bài đều hiện nguồn
        pending = con.execute("SELECT pending_exercise_id FROM path").fetchone()[0]
        key = json.loads(con.execute("SELECT answer FROM exercise WHERE id = ?", (pending,)).fetchone()[0])
        at.text_input[0].set_value(key).run()
        button(at, "Nộp bài tập").click().run()
        assert not at.exception
        assert "Đúng" in " ".join(s.value for s in at.success)
    assert con.execute("SELECT status FROM path").fetchone()[0] == "done"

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
    button(at, "Nộp bài tập").click().run()
    con = connect(db)
    pending = con.execute("SELECT pending_exercise_id FROM path").fetchone()[0]
    prompt = con.execute("SELECT prompt FROM exercise WHERE id = ?", (pending,)).fetchone()[0]

    again = app()                                                            # "tải lại trang": phiên mới
    assert not again.exception
    assert again.sidebar.radio[0].value == "3. Lộ trình"
    assert prompt in texts(again)
    assert "Chưa đúng" in " ".join(w.value for w in again.warning)            # phản hồi bài trước vẫn còn
