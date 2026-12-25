"""Lược đồ SQLite: 6 bảng của roadmap (kc, kc_edge, exercise, essay, attempt, mastery), bảng `path`
(thêm ngày 8) lưu trạng thái lộ trình đang chạy để tải lại trang không mất tiến độ, `essay_diag` (MR1) và
`chat` (MR6, lịch sử chatbot)."""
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
    hinted         INTEGER NOT NULL DEFAULT 0 CHECK (hinted IN (0,1)),   -- MR6: có xin gợi ý trước khi trả lời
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

-- Chatbot giải thích lỗi (MR6): lịch sử hỏi–đáp. Chỉ ghi, không ảnh hưởng mastery hay lộ trình.
CREATE TABLE IF NOT EXISTS chat (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     TEXT NOT NULL,
    page        TEXT NOT NULL CHECK (page IN ('diagnose','path','rewrite','tutor')),
    path_id     TEXT,
    step        INTEGER,                              -- bước lộ trình của bài tập đang hỏi
    exercise_id INTEGER REFERENCES exercise(id),
    essay_id    INTEGER REFERENCES essay(id),
    role        TEXT NOT NULL CHECK (role IN ('user','assistant')),
    kind        TEXT NOT NULL CHECK (kind IN ('explain','hint','free')),
    source      TEXT CHECK (source IN ('llm','template')),   -- câu trả lời: Qwen hay mẫu soạn sẵn
    text        TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    edit_index  INTEGER,                              -- lời giải thích một lỗi của bài viết (không thuộc mạch hội thoại)
    session_id  TEXT,                                 -- trang /tutor: phiên trò chuyện (chat_session.id)
    meta        TEXT                                  -- JSON: ý định, tham chiếu, nguồn, lượt luyện đính kèm
);
CREATE INDEX IF NOT EXISTS idx_chat_user ON chat(user_id, page, id);

CREATE TABLE IF NOT EXISTS mastery (
    user_id    TEXT NOT NULL,
    kc         TEXT NOT NULL REFERENCES kc(code),
    p          REAL NOT NULL CHECK (p > 0 AND p < 1),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, kc)
);

-- Sửa lỗi bài viết: quyết định chấp nhận / bỏ qua từng chỉnh sửa (edit_index = vị trí trong essay_diag.data["edits"]).
-- source: 'single' (bấm từng lỗi) hay 'bulk' ("Áp dụng tất cả lỗi") — để phân tích sau này tách hành vi có chủ ý với thao tác hàng loạt.
CREATE TABLE IF NOT EXISTS edit_decision (
    essay_id   INTEGER NOT NULL REFERENCES essay(id),
    edit_index INTEGER NOT NULL,
    decision   TEXT NOT NULL CHECK (decision IN ('accept','ignore')),
    source     TEXT NOT NULL DEFAULT 'single' CHECK (source IN ('single','bulk')),
    decided_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (essay_id, edit_index)
);

-- Luyện thêm theo kỹ năng: một lượt vài bài của MỘT KC, ngoài chặng (không đổi journey.phase). Bài đã làm nằm ở
-- attempt (drill_id); cập nhật mastery như bài luyện trong chặng.
CREATE TABLE IF NOT EXISTS drill (
    id                  TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL,
    kc                  TEXT NOT NULL REFERENCES kc(code),
    status              TEXT NOT NULL CHECK (status IN ('active','done')),
    step                INTEGER NOT NULL DEFAULT 0,
    k                   INTEGER NOT NULL,
    seed                INTEGER NOT NULL DEFAULT 0,
    pending_exercise_id INTEGER REFERENCES exercise(id),
    reviewing           INTEGER NOT NULL DEFAULT 0,
    hinted              INTEGER NOT NULL DEFAULT 0,
    exclude_ambiguous   INTEGER NOT NULL DEFAULT 0,      -- lượt mở từ chat: bỏ trắc nghiệm có != 1 phương án đúng
    created_at          TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_drill_user ON drill(user_id);

-- Giao diện web: hồ sơ người dùng; demo = 1 với hồ sơ mẫu (người học giả lập, scripts/seed_demo.py).
CREATE TABLE IF NOT EXISTS profile (
    user_id    TEXT PRIMARY KEY,
    demo       INTEGER NOT NULL DEFAULT 0 CHECK (demo IN (0,1)),
    created_at TEXT DEFAULT (datetime('now'))
);

-- Trợ lý đa lượt: phiên trò chuyện chung (trang /tutor) và trí nhớ của từng mạch hội thoại. thread là khóa chuỗi
-- path:<path_id>:<step> | essay:<essay_id> | tutor:<session_id>; focus là đối tượng đang bàn (JSON, do code giữ).
CREATE TABLE IF NOT EXISTS chat_session (
    id         TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL,
    title      TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_chat_session_user ON chat_session(user_id);
CREATE TABLE IF NOT EXISTS chat_memory (
    thread       TEXT PRIMARY KEY,
    user_id      TEXT NOT NULL,
    summary      TEXT,
    summary_upto INTEGER,
    focus        TEXT,
    updated_at   TEXT DEFAULT (datetime('now'))
);

-- Kho tri thức (scripts/build_kb.py ghi đè toàn bộ hai bảng này). kb_item: thẻ ngữ pháp (id grammar:K5) và bài đọc
-- (id reading:ose:...), body là JSON theo loại; reviewed = người dùng đã kiểm tay (thẻ chưa kiểm bị ẩn).
CREATE TABLE IF NOT EXISTS kb_item (
    id                TEXT PRIMARY KEY,
    kind              TEXT NOT NULL CHECK (kind IN ('grammar','reading')),
    title             TEXT NOT NULL,
    body              TEXT NOT NULL,
    cefr              TEXT,
    kc                TEXT REFERENCES kc(code),
    source            TEXT NOT NULL,
    license           TEXT NOT NULL,
    machine_generated INTEGER NOT NULL DEFAULT 0 CHECK (machine_generated IN (0,1)),
    reviewed          INTEGER NOT NULL DEFAULT 0 CHECK (reviewed IN (0,1))
);

-- Từ vựng NGSL: cấp theo CEFR-J/Octanove; nghĩa tiếng Việt do Qwen dịch (meaning_vi_source = 'qwen') hoặc người
-- dùng sửa ('manual'); meaning_vi_reviewed = đã kiểm tay. pos, cefr_by_pos, forms là JSON.
CREATE TABLE IF NOT EXISTS vocab (
    word                TEXT PRIMARY KEY,
    rank                INTEGER,
    pos                 TEXT NOT NULL DEFAULT '[]',
    cefr                TEXT,
    cefr_by_pos         TEXT NOT NULL DEFAULT '[]',
    definition_en       TEXT,
    example_en          TEXT,
    meaning_vi          TEXT,
    meaning_vi_source   TEXT CHECK (meaning_vi_source IN ('qwen','manual')),
    meaning_vi_reviewed INTEGER NOT NULL DEFAULT 0 CHECK (meaning_vi_reviewed IN (0,1)),
    forms               TEXT NOT NULL DEFAULT '[]',
    source              TEXT NOT NULL,
    license             TEXT NOT NULL
);

-- Dấu phiên bản của kho tri thức (key 'built_at', ghi mỗi lần build_kb): server dựng lại chỉ mục tìm kiếm khi đổi.
CREATE TABLE IF NOT EXISTS kb_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Cá nhân hóa: cấp theo kỹ năng (bài kiểm tra đầu vào; writing từ CEFR bài viết đầu). status skipped = bỏ qua bài kiểm tra.
CREATE TABLE IF NOT EXISTS learner_profile (
    user_id    TEXT NOT NULL,
    skill      TEXT NOT NULL CHECK (skill IN ('writing','grammar','vocabulary','reading')),
    level_low  TEXT,
    level_high TEXT,
    detail     TEXT,                                   -- JSON
    status     TEXT NOT NULL DEFAULT 'done' CHECK (status IN ('done','skipped')),
    updated_at TEXT,
    PRIMARY KEY (user_id, skill)
);

-- Sổ lỗi: lỗi từ bài viết, bài làm sai, hội thoại thực hành. ref: "<essay_id>:<edit_index>" | "<attempt_id>" | ...
CREATE TABLE IF NOT EXISTS error_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    TEXT NOT NULL,
    kc         TEXT NOT NULL,
    error_type TEXT,
    original   TEXT NOT NULL,
    correction TEXT NOT NULL,
    source     TEXT NOT NULL CHECK (source IN ('essay','exercise','conversation')),
    ref        TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (user_id, source, ref)
);
CREATE INDEX IF NOT EXISTS idx_error_log_user ON error_log(user_id, created_at);

-- Thực hành hội thoại đóng vai (P3 phần B). summary: JSON tóm tắt khi kết thúc phiên.
CREATE TABLE IF NOT EXISTS roleplay_session (
    id         TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL,
    situation  TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('active','done')),
    summary    TEXT,
    created_at TEXT NOT NULL,
    ended_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_roleplay_session_user ON roleplay_session(user_id, created_at);
-- Lượt: role user (lượt người học; errors = JSON chỉnh sửa có KC), bot (câu đóng vai), side (trả lời câu hỏi phụ).
CREATE TABLE IF NOT EXISTS roleplay_turn (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES roleplay_session(id),
    role       TEXT NOT NULL CHECK (role IN ('user','bot','side')),
    text       TEXT NOT NULL,
    side       INTEGER NOT NULL DEFAULT 0,         -- lượt người học là câu hỏi phụ (không tìm lỗi)
    errors     TEXT,
    source     TEXT CHECK (source IN ('llm','template')),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_roleplay_turn_session ON roleplay_turn(session_id, id);
-- Mục tiêu giao tiếp (P6 phần 4): kết quả chấm từng việc nhỏ khi kết thúc phiên (line: số lượt người học làm bằng
-- chứng, 1-based, bỏ câu hỏi phụ) và mức thành thạo Giao tiếp theo cấp của tình huống (BKT).
CREATE TABLE IF NOT EXISTS talk_goal_result (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id     TEXT NOT NULL REFERENCES roleplay_session(id),
    user_id        TEXT NOT NULL,
    level          TEXT NOT NULL,
    goal_id        TEXT NOT NULL,
    achieved       INTEGER NOT NULL CHECK (achieved IN (0,1)),
    line           INTEGER,
    mastery_before REAL,
    mastery_after  REAL,
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_talk_goal_result_user ON talk_goal_result(user_id, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_talk_goal_result ON talk_goal_result(session_id, goal_id);
-- nhật ký thời gian phản hồi của API (server/timing.py): đường dẫn MẪU (không chứa id), mili giây.
CREATE TABLE IF NOT EXISTS api_timing (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    route      TEXT NOT NULL,
    method     TEXT NOT NULL,
    status     INTEGER NOT NULL,
    ms         REAL NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_api_timing_route ON api_timing(route, created_at);
CREATE TABLE IF NOT EXISTS talk_mastery (
    user_id    TEXT NOT NULL,
    level      TEXT NOT NULL,
    p          REAL NOT NULL,
    updated_at TEXT,
    PRIMARY KEY (user_id, level)
);

-- Lịch ôn Leitner theo KC; due_on là ngày lịch 'YYYY-MM-DD'.
CREATE TABLE IF NOT EXISTS review_box (
    user_id    TEXT NOT NULL,
    kc         TEXT NOT NULL,
    box        INTEGER NOT NULL,
    due_on     TEXT NOT NULL,
    updated_at TEXT,
    PRIMARY KEY (user_id, kc)
);

-- Lịch sử mastery: mỗi lần mastery đổi (khởi tạo từ bài viết, chặng, luyện thêm, kiểm tra đầu vào, ôn).
CREATE TABLE IF NOT EXISTS mastery_history (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    kc      TEXT NOT NULL,
    p       REAL NOT NULL,
    source  TEXT NOT NULL CHECK (source IN ('essay','path','drill','placement','review')),
    ref     TEXT,
    at      TEXT NOT NULL,
    UNIQUE (user_id, kc, source, ref)
);
CREATE INDEX IF NOT EXISTS idx_mastery_history ON mastery_history(user_id, kc, at);

-- Luyện từ vựng (P6): câu ví dụ lấy từ bài đọc (nội dung, dựng lại cùng kho), thẻ Leitner theo từ,
-- mức nắm vững BKT theo nhóm từ, lượt học. Nhóm từ không nằm trong bảng kc, bài không nằm trong exercise.
CREATE TABLE IF NOT EXISTS vocab_example (
    word       TEXT NOT NULL,
    sentence   TEXT NOT NULL,
    form       TEXT NOT NULL,
    char_start INTEGER NOT NULL,
    reading_id TEXT NOT NULL,
    cefr       TEXT
);
CREATE INDEX IF NOT EXISTS idx_vocab_example_word ON vocab_example(word);

CREATE TABLE IF NOT EXISTS vocab_card (
    user_id    TEXT NOT NULL,
    word       TEXT NOT NULL,
    box        INTEGER NOT NULL,
    due_on     TEXT NOT NULL,
    created_at TEXT,
    updated_at TEXT,
    PRIMARY KEY (user_id, word)
);
CREATE INDEX IF NOT EXISTS idx_vocab_card_due ON vocab_card(user_id, due_on);

CREATE TABLE IF NOT EXISTS vocab_mastery (
    user_id    TEXT NOT NULL,
    group_id   TEXT NOT NULL,
    p          REAL NOT NULL,
    updated_at TEXT,
    PRIMARY KEY (user_id, group_id)
);

CREATE TABLE IF NOT EXISTS vocab_session (
    id         TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL,
    group_id   TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('active','done')),
    step       INTEGER NOT NULL DEFAULT 0,
    k          INTEGER NOT NULL,
    state      TEXT NOT NULL,
    pending    TEXT,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_vocab_session_user ON vocab_session(user_id, status);

CREATE TABLE IF NOT EXISTS vocab_attempt (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        TEXT NOT NULL,
    session_id     TEXT,
    group_id       TEXT NOT NULL,
    word           TEXT NOT NULL,
    kind           TEXT NOT NULL CHECK (kind IN ('meaning','fill')),
    answer         TEXT,
    correct        INTEGER NOT NULL CHECK (correct IN (0,1)),
    mastery_before REAL,
    mastery_after  REAL,
    created_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_vocab_attempt_user ON vocab_attempt(user_id, group_id);

-- Điểm ngữ pháp (P6 phần 2): nhãn điểm cho bài trong kho chung thuộc 9 KC ngữ pháp (scripts/classify_grammar_points.py,
-- dựng lại khi nạp lại kho). point = id trong data/curated/grammar_points.yaml hoặc '<kc>_other'.
CREATE TABLE IF NOT EXISTS exercise_point (
    exercise_id INTEGER PRIMARY KEY REFERENCES exercise(id),
    kc          TEXT NOT NULL,
    point       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_exercise_point ON exercise_point(point);

-- Đọc hiểu (P6 phần 3): phần bài đã dùng để sinh câu hỏi, câu hỏi do Qwen sinh đã qua kiểm tra tự trả lời
-- (nạp từ data/processed/reading/questions.jsonl), lượt trả lời và mức nắm vững 4 kỹ năng đọc (không vào bảng kc).
CREATE TABLE IF NOT EXISTS reading_text (
    reading_id TEXT PRIMARY KEY,
    text       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reading_question (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    reading_id TEXT NOT NULL,
    position   INTEGER NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('main','detail','vocab','inference')),
    question   TEXT NOT NULL,
    options    TEXT NOT NULL,
    answer     INTEGER NOT NULL,
    evidence   TEXT
);
CREATE INDEX IF NOT EXISTS idx_reading_question ON reading_question(reading_id);
CREATE TABLE IF NOT EXISTS reading_attempt (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        TEXT NOT NULL,
    reading_id     TEXT NOT NULL,
    question_id    INTEGER NOT NULL,
    answer         INTEGER,
    correct        INTEGER NOT NULL CHECK (correct IN (0,1)),
    skill          TEXT NOT NULL,
    mastery_before REAL,
    mastery_after  REAL,
    created_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_reading_attempt ON reading_attempt(user_id, reading_id);
CREATE TABLE IF NOT EXISTS reading_mastery (
    user_id    TEXT NOT NULL,
    skill      TEXT NOT NULL,
    p          REAL NOT NULL,
    updated_at TEXT,
    PRIMARY KEY (user_id, skill)
);

-- Bài kiểm tra đầu vào và lượt ôn: trạng thái (JSON) và bài đang chờ; bài đã làm nằm ở attempt (kind).
CREATE TABLE IF NOT EXISTS quiz (
    id                  TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL,
    kind                TEXT NOT NULL CHECK (kind IN ('placement','review')),
    status              TEXT NOT NULL CHECK (status IN ('active','done')),
    step                INTEGER NOT NULL DEFAULT 0,
    k                   INTEGER NOT NULL,
    state               TEXT NOT NULL,
    pending_exercise_id INTEGER REFERENCES exercise(id),
    reviewing           INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT
);
CREATE INDEX IF NOT EXISTS idx_quiz_user ON quiz(user_id, kind, status);
"""


def connect(path: Path | str, check_same_thread: bool = True) -> sqlite3.Connection:
    """check_same_thread=False cho giao diện Streamlit (một kết nối dùng chung giữa các luồng)."""
    con = sqlite3.connect(str(path), check_same_thread=check_same_thread)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def create_schema(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)
    _migrate(con)


def _migrate(con: sqlite3.Connection) -> None:
    """Thêm cột mới vào DB tạo trước đó (CREATE TABLE IF NOT EXISTS không sửa bảng đã có)."""
    cols = {r[1] for r in con.execute("PRAGMA table_info(attempt)")}
    if "hinted" not in cols:                                    # MR6
        with con:
            con.execute("ALTER TABLE attempt ADD COLUMN hinted INTEGER NOT NULL DEFAULT 0 CHECK (hinted IN (0,1))")
    if "drill_id" not in cols:                                  # luyện thêm theo kỹ năng
        with con:
            con.execute("ALTER TABLE attempt ADD COLUMN drill_id TEXT REFERENCES drill(id)")
    with con:                                                   # đếm/tra attempt theo lượt luyện
        con.execute("CREATE INDEX IF NOT EXISTS idx_attempt_drill ON attempt(drill_id)")
    cols = {r[1] for r in con.execute("PRAGMA table_info(essay)")}
    if "path_id" not in cols:                                   # giao diện web: bài kiểm tra cuối chặng
        with con:
            con.execute("ALTER TABLE essay ADD COLUMN path_id TEXT REFERENCES path(id)")
    _rebuild_chat(con)
    cols = {r[1] for r in con.execute("PRAGMA table_info(drill)")}
    if "exclude_ambiguous" not in cols:                         # trợ lý đa lượt: luyện trong khung chat
        with con:
            con.execute("ALTER TABLE drill ADD COLUMN exclude_ambiguous INTEGER NOT NULL DEFAULT 0")
    if "point" not in cols:                                     # luyện theo điểm ngữ pháp (P6 phần 2)
        with con:
            con.execute("ALTER TABLE drill ADD COLUMN point TEXT")
    if "owner_user_id" not in {r[1] for r in con.execute("PRAGMA table_info(exercise)")}:   # bài từ lỗi cá nhân
        with con:
            con.execute("ALTER TABLE exercise ADD COLUMN owner_user_id TEXT")
    if "kind" not in {r[1] for r in con.execute("PRAGMA table_info(attempt)")}:   # path|drill|placement|review
        with con:
            con.execute("ALTER TABLE attempt ADD COLUMN kind TEXT")
    with con:
        con.execute("CREATE INDEX IF NOT EXISTS idx_exercise_owner ON exercise(owner_user_id, kc)")
    _backfill_personal(con)
    with con:                                                   # mỗi chặng tối đa một bài kiểm tra
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_essay_checkpoint ON essay(path_id) WHERE path_id IS NOT NULL")


def _backfill_personal(con: sqlite3.Connection) -> None:
    """Cá nhân hóa: điền lịch sử mastery, sổ lỗi và lịch ôn cho dữ liệu có từ trước (chạy lại không nhân đôi)."""
    if not {"mastery", "attempt", "exercise", "essay"} <= {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}:
        return
    if not {"answer", "mastery_before", "mastery_after", "path_id"} <= {r[1] for r in con.execute(
            "PRAGMA table_info(attempt)")}:                     # bảng attempt rút gọn (chỉ gặp trong test)
        return
    from src.personal.errors import backfill_errors
    from src.personal.history import backfill_history
    backfill_history(con)
    if not con.execute("SELECT 1 FROM error_log LIMIT 1").fetchone():   # chỉ lần đầu: sau đó hook tự ghi
        backfill_errors(con)
    if not con.execute("SELECT 1 FROM review_box LIMIT 1").fetchone():  # chỉ lần đầu: sau đó submit_attempt tự ghi
        from src.config import load_settings
        from src.personal.review import backfill_review
        cfg = load_settings()
        backfill_review(con, cfg["mastery"]["theta"], int(cfg["mastery"].get("min_correct", 0)),
                        cfg["personal"]["review"]["intervals_days"])


def _rebuild_chat(con: sqlite3.Connection) -> None:
    """Bảng chat tạo trước trợ lý đa lượt có CHECK page không nhận 'tutor' (SQLite không sửa được CHECK bằng ALTER)
    và có thể thiếu cột edit_index/session_id/meta: dựng lại bảng theo lược đồ mới, chép dữ liệu, giữ id."""
    row = con.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'chat'").fetchone()
    if row is None or "'tutor'" in row[0]:
        return
    old = [r[1] for r in con.execute("PRAGMA table_info(chat)")]
    ddl = SCHEMA[SCHEMA.index("CREATE TABLE IF NOT EXISTS chat ("):]
    ddl = ddl[:ddl.index(");") + 2].replace("CREATE TABLE IF NOT EXISTS chat (", "CREATE TABLE chat_new (")
    con.execute("PRAGMA foreign_keys = OFF")
    try:
        with con:
            con.execute("DROP TABLE IF EXISTS chat_new")          # lần dựng trước bị ngắt giữa chừng
            con.execute(ddl)
            cols = ", ".join(c for c in old if c in {"id", "user_id", "page", "path_id", "step", "exercise_id",
                                                     "essay_id", "role", "kind", "source", "text", "created_at",
                                                     "edit_index", "session_id", "meta"})
            con.execute(f"INSERT INTO chat_new({cols}) SELECT {cols} FROM chat")
            con.execute("DROP TABLE chat")
            con.execute("ALTER TABLE chat_new RENAME TO chat")
            con.execute("CREATE INDEX IF NOT EXISTS idx_chat_user ON chat(user_id, page, id)")
    finally:
        con.execute("PRAGMA foreign_keys = ON")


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
