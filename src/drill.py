"""Luyện thêm theo kỹ năng: một lượt `analysis.drill_length` bài của MỘT KC, người học tự chọn (từ thẻ lỗi, tóm tắt
lỗi hay trang kỹ năng). Ngoài chặng: không đụng bảng path nên journey.phase không đổi; mastery cập nhật như bài
luyện trong chặng (BKT, gợi ý giảm trọng số). Mỗi người tối đa một lượt đang mở.

    d = DrillSession.start(con, user, "K5", bank, settings)   # đang có lượt mở thì trả lượt đó (dù khác KC)
    d.current() / d.hint() / d.submit(answer) / d.next() / d.summary()
Chọn bài bằng D-Agent (ExerciseBank.pick), seed theo (seed, id, bước): tải lại trang ra cùng bài.
"""
import json
import random
import sqlite3

from src.bank.grade import single_correct_option
from src.bkt.store import get_mastery, load_exercise, submit_attempt
from src.config import load_settings
from src.personal.own_exercises import pick_own
from src.grammar.points import points_of
from src.planner.path import ExerciseBank
from src.planner.session import _reserved, _seen

_FEEDBACK_SQL = ("SELECT a.*, e.answer AS key, e.type, e.difficulty, e.kc FROM attempt a "
                 "JOIN exercise e ON e.id = a.exercise_id WHERE a.drill_id = ? ")


def _feedback(con: sqlite3.Connection, row) -> dict:
    return {"exercise_id": row["exercise_id"], "kc": row["kc"], "agent": row["agent"], "step": row["step"],
            "correct": bool(row["correct"]), "key": json.loads(row["key"]), "type": row["type"],
            "difficulty": row["difficulty"], "before": row["mastery_before"], "after": row["mastery_after"],
            "answer": json.loads(row["answer"]) if row["answer"] is not None else None,
            "hinted": bool(row["hinted"]), "exercise": load_exercise(con, row["exercise_id"])}


def point_bank(con: sqlite3.Connection, point: str) -> ExerciseBank:
    """Kho con: bài trong kho chung đã được gán vào điểm ngữ pháp `point` (không gồm bài cá nhân)."""
    return ExerciseBank([dict(r) for r in con.execute(
        "SELECT e.id, e.kc, e.difficulty, e.type FROM exercise e JOIN exercise_point p ON p.exercise_id = e.id "
        "WHERE p.point = ? AND e.owner_user_id IS NULL ORDER BY e.id", (point,))])


def ambiguous_ids(con: sqlite3.Connection, kc: str) -> set[int]:
    """Bài trắc nghiệm của KC có 0 hoặc ≥ 2 phương án được chấm đúng."""
    out = set()
    for r in con.execute("SELECT id, type, options, answer FROM exercise WHERE kc = ? AND type IN ('choose','mcq4')",
                         (kc,)):
        ex = {"type": r["type"], "options": json.loads(r["options"]) if r["options"] else None,
              "answer": json.loads(r["answer"])}
        if not single_correct_option(ex):
            out.add(r["id"])
    return out


class DrillSession:
    def __init__(self, con, row, bank: ExerciseBank | None = None, settings: dict | None = None):
        self.con, self.cfg = con, settings or load_settings()
        self._bank = bank
        self.id, self.user_id, self.kc = row["id"], row["user_id"], row["kc"]
        self.status, self.step, self.k, self.seed = row["status"], row["step"], row["k"], row["seed"]
        self.pending = row["pending_exercise_id"]
        self.reviewing, self.hinted = bool(row["reviewing"]), bool(row["hinted"])
        self.exclude_ambiguous = bool(row["exclude_ambiguous"])
        self.point = row["point"] if "point" in row.keys() else None   # luyện theo điểm ngữ pháp (P6 phần 2)
        if self.point:
            self._bank = None                    # kho con chỉ gồm bài của điểm, dựng khi cần
        self.resumed = False                     # start() trả lượt cũ đang mở (có thể khác KC được yêu cầu)

    @property
    def bank(self) -> ExerciseBank:
        if self._bank is None:
            self._bank = point_bank(self.con, self.point) if self.point else ExerciseBank.from_db(self.con)
        return self._bank

    # --- tạo / nạp ----------------------------------------------------------
    @classmethod
    def load(cls, con, user_id, bank=None, settings=None) -> "DrillSession | None":
        row = con.execute("SELECT * FROM drill WHERE user_id = ? ORDER BY rowid DESC LIMIT 1", (user_id,)).fetchone()
        return cls(con, row, bank, settings) if row else None

    @classmethod
    def start(cls, con, user_id, kc, bank=None, settings=None, exclude_ambiguous: bool = False,
              point: str | None = None) -> "DrillSession":
        existing = cls.load(con, user_id, bank, settings)
        if existing and existing.status == "active":
            existing.resumed = True
            return existing
        cfg = settings or load_settings()
        if point:
            if point not in {p["id"] for p in points_of(kc)}:
                raise ValueError("Điểm ngữ pháp này không thuộc kỹ năng đã chọn.")
            bank = point_bank(con, point)
            if not bank.candidates(kc):
                raise ValueError("Điểm ngữ pháp này chưa có bài trong kho.")
        bank = bank or ExerciseBank.from_db(con)
        if not bank.candidates(kc):
            raise ValueError("Kỹ năng này chưa có bài luyện trong kho.")
        if kc not in get_mastery(con, user_id):
            raise ValueError("Hãy viết bài chẩn đoán trước khi luyện thêm.")
        n = con.execute("SELECT COUNT(*) FROM drill WHERE user_id = ?", (user_id,)).fetchone()[0]
        drill_id = f"{user_id}-d{n + 1}"
        with con:
            con.execute("INSERT INTO drill(id, user_id, kc, status, step, k, seed, exclude_ambiguous, point) "
                        "VALUES (?,?,?,?,?,?,?,?,?)",
                        (drill_id, user_id, kc, "active", 0, int(cfg["analysis"]["drill_length"]), 0,
                         int(exclude_ambiguous), point))
        s = cls(con, con.execute("SELECT * FROM drill WHERE id = ?", (drill_id,)).fetchone(), bank, cfg)
        s._advance()
        return s

    # --- đọc ----------------------------------------------------------------
    def current(self) -> dict | None:
        if self.status != "active" or self.pending is None:
            return None
        return {"step": self.step + 1, "kc": self.kc, "exercise": load_exercise(self.con, self.pending)}

    def last_feedback(self) -> dict | None:
        row = self.con.execute(_FEEDBACK_SQL + "ORDER BY a.id DESC LIMIT 1", (self.id,)).fetchone()
        return _feedback(self.con, row) if row else None

    def history(self) -> list[dict]:
        return [_feedback(self.con, r) for r in self.con.execute(_FEEDBACK_SQL + "ORDER BY a.id", (self.id,))]

    def summary(self) -> dict:
        h = self.history()
        return {"kc": self.kc, "n": len(h), "correct": sum(x["correct"] for x in h),
                "before": h[0]["before"] if h else None, "after": h[-1]["after"] if h else None}

    # --- ghi ----------------------------------------------------------------
    def hint(self) -> None:
        if self.status != "active" or self.pending is None or self.reviewing:
            raise RuntimeError("Không có bài nào đang chờ trả lời")
        if not self.hinted:
            self.hinted = True
            self._save()

    def next(self) -> None:
        if self.reviewing:
            self.reviewing = False
            self._save()

    def submit(self, answer) -> dict:
        if self.status != "active" or self.pending is None:
            raise RuntimeError(f"Lượt luyện thêm {self.id} đã kết thúc")
        submit_attempt(self.con, self.user_id, self.pending, answer, path_id=None, step=self.step + 1,
                       params=self.cfg["bkt"], hinted=self.hinted,
                       hint_weight=(self.cfg.get("chat") or {}).get("hint_weight", 1.0), drill_id=self.id)
        self.step += 1
        self.reviewing, self.hinted = True, False
        if self.step >= self.k:
            self.status, self.pending = "done", None
            self._save()
        else:
            self._advance()
        return self.last_feedback()

    def _advance(self) -> None:
        mastery = get_mastery(self.con, self.user_id)
        rng = random.Random(f"{self.seed}:{self.id}:{self.step + 1}")
        seen = {**_seen(self.con, self.user_id), **_reserved(self.con, self.user_id)}
        if self.exclude_ambiguous:                       # coi như đã làm rất lâu: chỉ chọn khi không còn bài nào khác
            seen.update({i: 10**12 for i in ambiguous_ids(self.con, self.kc)})
        own = None if self.point else pick_own(self.con, self.user_id, self.kc, mastery.get(self.kc, 0.5), seen, rng)
        ex = own or self.bank.pick(self.kc, mastery.get(self.kc, 0.5), seen, rng)   # lỗi của chính mình trước
        if ex is None:
            self.status, self.pending = "done", None
        else:
            self.pending = ex["id"]
        self._save()

    def _save(self) -> None:
        with self.con:
            self.con.execute("UPDATE drill SET status = ?, step = ?, pending_exercise_id = ?, reviewing = ?, "
                             "hinted = ? WHERE id = ?",
                             (self.status, self.step, self.pending, int(self.reviewing), int(self.hinted), self.id))
