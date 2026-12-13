"""Lược đồ SQLite: 6 bảng của roadmap (kc, kc_edge, exercise, essay, attempt, mastery) và bảng `path`
(thêm ngày 8) lưu trạng thái lộ trình đang chạy để tải lại trang không mất tiến độ."""
import json
import sqlite3
from pathlib import Path

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS kc (
    code         TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    criterion    TEXT NOT NULL CHECK (criterion IN
                 ('cohesion','syntax','vocabulary','phraseology','grammar','conventions')),
    cefr         TEXT NOT NULL CHECK (cefr IN ('A1','A2','B1','B2','C1','C2')),
    description  TEXT,
    errant_types TEXT NOT NULL DEFAULT '[]'          -- JSON list
);

CREATE TABLE IF NOT EXISTS kc_edge (
    src  TEXT NOT NULL REFERENCES kc(code),
    dst  TEXT NOT NULL REFERENCES kc(code),
    type TEXT NOT NULL CHECK (type IN ('prereq','similar')),
    PRIMARY KEY (src, dst, type),
    CHECK (src <> dst)
);

CREATE TABLE IF NOT EXISTS exercise (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    kc         TEXT NOT NULL REFERENCES kc(code),
    type       TEXT NOT NULL CHECK (type IN ('choose','mcq4','fill','fix','order')),
    prompt     TEXT NOT NULL,
    options    TEXT,                                   -- JSON list hoặc NULL
    answer     TEXT NOT NULL,                          -- JSON (chuỗi hoặc list đáp án chấp nhận)
    difficulty REAL NOT NULL CHECK (difficulty BETWEEN 0 AND 1),
    cefr       TEXT,
    source     TEXT NOT NULL                           -- JSON: kho/sách, mã bài, số câu
);
CREATE INDEX IF NOT EXISTS idx_exercise_kc ON exercise(kc, difficulty);

CREATE TABLE IF NOT EXISTS essay (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     TEXT NOT NULL,
    round       INTEGER NOT NULL DEFAULT 1,            -- 1 = bài chẩn đoán, 2 = viết lại...
    prompt      TEXT,
    text        TEXT NOT NULL,
    word_count  INTEGER,
    cohesion    REAL, syntax REAL, vocabulary REAL,
    phraseology REAL, grammar REAL, conventions REAL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS attempt (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        TEXT NOT NULL,
    exercise_id    INTEGER NOT NULL REFERENCES exercise(id),
    path_id        TEXT,
    step           INTEGER,
    agent          TEXT CHECK (agent IN ('P','S','rule','random','fixed')),
    answer         TEXT,
    correct        INTEGER NOT NULL CHECK (correct IN (0,1)),
    mastery_before REAL,
    mastery_after  REAL,
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_attempt_user ON attempt(user_id, created_at);

-- Lộ trình (ngày 8): trạng thái planner (KC hiện tại, nhánh S, lịch sử mức tăng...) dạng JSON và bài đang chờ.
-- Các bước đã làm nằm ở attempt (path_id).
CREATE TABLE IF NOT EXISTS path (
    id                  TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL,
    status              TEXT NOT NULL CHECK (status IN ('active','done')),
    step                INTEGER NOT NULL DEFAULT 0,          -- số bài đã nộp
    k                   INTEGER NOT NULL,                    -- độ dài tối đa
    seed                INTEGER,
    state               TEXT NOT NULL,                       -- JSON
    pending_exercise_id INTEGER REFERENCES exercise(id),
    pending_kc          TEXT,
    pending_agent       TEXT,
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_path_user ON path(user_id);

-- Chẩn đoán theo KC của một bài viết (MR1): số lỗi, tỉ lệ, KC được điều chỉnh, các chỉnh sửa — JSON.
CREATE TABLE IF NOT EXISTS essay_diag (
    essay_id   INTEGER PRIMARY KEY REFERENCES essay(id),
    data       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS mastery (
    user_id    TEXT NOT NULL,
    kc         TEXT NOT NULL REFERENCES kc(code),
    p          REAL NOT NULL CHECK (p > 0 AND p < 1),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, kc)
);
-- Hội thoại gia sư AI: nhiều phiên cho mỗi người học, lưu được sau khi tải lại ứng dụng.
CREATE TABLE IF NOT EXISTS chat_session (
    id         TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL,
    title      TEXT NOT NULL DEFAULT 'Cuộc trò chuyện mới',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_chat_session_user ON chat_session(user_id, updated_at);

CREATE TABLE IF NOT EXISTS chat_message (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   TEXT NOT NULL REFERENCES chat_session(id) ON DELETE CASCADE,
    role         TEXT NOT NULL CHECK (role IN ('user','assistant')),
    content      TEXT NOT NULL,
    intent       TEXT,
    source       TEXT,
    context_json TEXT,
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_chat_message_session ON chat_message(session_id, id);

-- Câu luyện tập đang chờ theo từng phiên gia sư; đáp án vẫn chỉ nằm trong bảng exercise.
CREATE TABLE IF NOT EXISTS chat_practice_state (
    session_id  TEXT PRIMARY KEY REFERENCES chat_session(id) ON DELETE CASCADE,
    user_id     TEXT NOT NULL,
    exercise_id INTEGER NOT NULL REFERENCES exercise(id),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

"""


def connect(path: Path | str, check_same_thread: bool = True) -> sqlite3.Connection:
    """check_same_thread=False cho giao diện Streamlit (một kết nối dùng chung giữa các luồng)."""
    con = sqlite3.connect(str(path), check_same_thread=check_same_thread)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def create_schema(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)


def migrate_split_mastery(con: sqlite3.Connection, kcs: list[dict]) -> int:
    """KC tách ra (trường split_from trong kc.yaml, MR3): người dùng chưa có mastery cho KC mới nhận giá trị của
    KC gốc (trước khi tách hai phần dùng chung một giá trị). Trả về số dòng thêm."""
    n = 0
    with con:
        for k in kcs:
            if k.get("split_from"):
                cur = con.execute(
                    "INSERT INTO mastery(user_id, kc, p) SELECT m.user_id, ?, m.p FROM mastery m "
                    "WHERE m.kc = ? AND NOT EXISTS (SELECT 1 FROM mastery x WHERE x.user_id = m.user_id AND x.kc = ?)",
                    (k["code"], k["split_from"], k["code"]))
                n += cur.rowcount
    return n


def load_graph(con: sqlite3.Connection, kcs: list[dict], edges: dict) -> None:
    """Nạp lại toàn bộ kc và kc_edge từ cấu hình (ghi đè)."""
    with con:
        con.execute("DELETE FROM kc_edge")
        con.executemany(
            "INSERT OR REPLACE INTO kc(code,name,criterion,cefr,description,errant_types) VALUES (?,?,?,?,?,?)",
            [(k["code"], k["name"], k["criterion"], k["cefr"], k.get("description"),
              json.dumps(k.get("errant", []))) for k in kcs],
        )
        rows = [(s, d, "prereq") for s, d in edges.get("prerequisite", [])]
        rows += [(s, d, "similar") for s, d in edges.get("similar", [])]
        con.executemany("INSERT INTO kc_edge(src,dst,type) VALUES (?,?,?)", rows)
