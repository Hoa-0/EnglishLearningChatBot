"""Lộ trình chạy từng bước, trạng thái lưu trong bảng `path` (ngày 8).

    s = PathSession.start(con, user)        # hoặc PathSession.load(con, user) sau khi tải lại trang
    cur = s.current()                       # {"step", "kc", "agent", "exercise"} hoặc None khi xong
    s.hint()                                # MR6: đánh dấu đã xin gợi ý cho bài đang chờ
    fb = s.submit(answer)                   # chấm, cập nhật mastery, ghi attempt, chọn bài kế tiếp
    s.reviewing                             # True sau khi nộp: giao diện hiện kết quả bài vừa làm
    s.next()                                # người học bấm "Câu tiếp theo": hết xem kết quả
Chọn bài dùng seed theo (seed, path_id, bước) nên tải lại trang luôn ra cùng bài đang chờ. Cờ xem kết quả và
cờ gợi ý nằm trong state JSON nên tải lại trang vẫn đúng chỗ.
"""
import json
import random
import sqlite3
from collections import defaultdict

from src.bkt.evidence import correct_counts, min_correct
from src.bkt.store import get_mastery, load_exercise, submit_attempt
from src.config import load_criteria, load_settings
from src.kc.graph import SkillGraph
from src.planner.goals import select_goals
from src.planner.greedy import next_step_g
from src.planner.path import ExerciseBank, PathState, next_step
from src.personal.own_exercises import pick_own


def _latest_scores(con: sqlite3.Connection, user_id: str) -> dict[str, float]:
    """Điểm của bài viết MỚI NHẤT (chẩn đoán hoặc bài kiểm tra cuối chặng): mục tiêu chặng sau theo bài mới."""
    row = con.execute("SELECT * FROM essay WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                      (user_id,)).fetchone()
    if row is None:
        raise ValueError(f"Người dùng {user_id} chưa có bài chẩn đoán")
    return {c: row[c] for c in load_criteria()}


def _seen(con: sqlite3.Connection, user_id: str) -> dict[int, int]:
    return {r[0]: r[1] for r in con.execute(
        "SELECT exercise_id, MAX(id) FROM attempt WHERE user_id = ? GROUP BY exercise_id", (user_id,))}


def _reserved(con: sqlite3.Connection, user_id: str) -> dict[int, int]:
    """Bài đang chờ trả lời ở chặng, lượt luyện thêm, bài kiểm tra đầu vào và lượt ôn: không được chọn lại ở nơi kia (lộ đáp án). Giá trị rất lớn
    để D-Agent coi như vừa làm (khi đã làm hết thì bài này xếp sau cùng)."""
    rows = list(con.execute("SELECT pending_exercise_id FROM path WHERE user_id = ? AND status = 'active'", (user_id,)))
    if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'drill'").fetchone():
        rows += list(con.execute("SELECT pending_exercise_id FROM drill WHERE user_id = ? AND status = 'active'",
                                 (user_id,)))
    if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'quiz'").fetchone():    # bài kiểm tra đầu vào / lượt ôn
        rows += list(con.execute("SELECT pending_exercise_id FROM quiz WHERE user_id = ? AND status = 'active'",
                                 (user_id,)))
    return {r[0]: 10 ** 12 for r in rows if r[0] is not None}


def _dump_state(st: PathState, goal_criteria: list[str], ui: dict | None = None) -> str:
    return json.dumps({"goals": st.goals, "goal_criteria": goal_criteria, "current": st.current,
                       "gains": dict(st.gains), "detour": st.detour, "s_used": sorted(st.s_used), **(ui or {})})


def _load_state(raw: str) -> tuple[PathState, list[str], dict]:
    d = json.loads(raw)
    st = PathState(goals=d["goals"], current=d["current"], detour=d["detour"], s_used=set(d["s_used"]))
    st.gains = defaultdict(list, d["gains"])
    ui = {"reviewing": bool(d.get("reviewing", False)), "hinted": bool(d.get("hinted", False))}
    return st, d["goal_criteria"], ui


class PathSession:
    def __init__(self, con, row, graph=None, bank=None, settings=None):
        self.con = con
        self.cfg = settings or load_settings()
        self.graph = graph or SkillGraph()
        self._bank = bank
        self.path_id, self.user_id = row["id"], row["user_id"]
        self.status, self.step, self.k, self.seed = row["status"], row["step"], row["k"], row["seed"]
        self.state, self.goal_criteria, ui = _load_state(row["state"])
        self.state.min_correct = min_correct(self.cfg)     # số câu đúng đọc lại từ attempt ở mỗi bước (không lưu JSON)
        self.reviewing, self.hinted = ui["reviewing"], ui["hinted"]
        self.pending = (row["pending_exercise_id"], row["pending_kc"], row["pending_agent"])

    @property
    def bank(self) -> ExerciseBank:
        if self._bank is None:
            self._bank = ExerciseBank.from_db(self.con)
        return self._bank

    # --- tạo / nạp ----------------------------------------------------------
    @classmethod
    def load(cls, con, user_id, **kw) -> "PathSession | None":
        row = con.execute("SELECT * FROM path WHERE user_id = ? ORDER BY rowid DESC LIMIT 1",
                          (user_id,)).fetchone()
        return cls(con, row, **kw) if row else None

    @classmethod
    def start(cls, con, user_id, k=None, seed=None, graph=None, bank=None, settings=None) -> "PathSession":
        """Lộ trình mới; nếu người dùng đang có lộ trình chưa xong thì trả lại lộ trình đó."""
        existing = cls.load(con, user_id, graph=graph, bank=bank, settings=settings)
        if existing and existing.status == "active":
            return existing
        cfg = settings or load_settings()
        mastery = get_mastery(con, user_id)
        if not mastery:
            raise ValueError(f"Người dùng {user_id} chưa có mastery (chưa chẩn đoán)")
        crit, goals = select_goals(_latest_scores(con, user_id), mastery, settings=cfg,
                                   correct=correct_counts(con, user_id))
        n = con.execute("SELECT COUNT(*) FROM path WHERE user_id = ?", (user_id,)).fetchone()[0]
        path_id = f"{user_id}-{n + 1}"
        with con:
            con.execute("INSERT INTO path(id, user_id, status, step, k, seed, state) VALUES (?,?,?,?,?,?,?)",
                        (path_id, user_id, "active", 0, k or cfg["planner"]["path_length"],
                         0 if seed is None else seed, _dump_state(PathState(goals=goals), crit)))
        row = con.execute("SELECT * FROM path WHERE id = ?", (path_id,)).fetchone()
        s = cls(con, row, graph=graph, bank=bank, settings=cfg)
        s._advance()
        return s

    # --- đọc ----------------------------------------------------------------
    def current(self) -> dict | None:
        ex_id, kc, agent = self.pending
        if self.status != "active" or ex_id is None:
            return None
        return {"step": self.step + 1, "kc": kc, "agent": agent, "exercise": load_exercise(self.con, ex_id)}

    def last_feedback(self) -> dict | None:
        row = self.con.execute(
            "SELECT a.*, e.answer AS key, e.type, e.difficulty, e.kc FROM attempt a "
            "JOIN exercise e ON e.id = a.exercise_id WHERE a.path_id = ? ORDER BY a.id DESC LIMIT 1",
            (self.path_id,)).fetchone()
        if row is None:
            return None
        return {"exercise_id": row["exercise_id"], "kc": row["kc"], "agent": row["agent"], "step": row["step"],
                "correct": bool(row["correct"]), "key": json.loads(row["key"]), "type": row["type"],
                "difficulty": row["difficulty"], "before": row["mastery_before"], "after": row["mastery_after"],
                "answer": json.loads(row["answer"]) if row["answer"] is not None else None,
                "hinted": bool(row["hinted"]), "exercise": load_exercise(self.con, row["exercise_id"])}

    def history(self) -> list[dict]:
        rows = self.con.execute(
            "SELECT a.step, a.agent, a.correct, a.mastery_before, a.mastery_after, a.hinted, e.kc, e.type, e.difficulty, "
            "e.id AS exercise_id FROM attempt a JOIN exercise e ON e.id = a.exercise_id "
            "WHERE a.path_id = ? ORDER BY a.id", (self.path_id,)).fetchall()
        return [{"step": r["step"], "kc": r["kc"], "agent": r["agent"], "exercise_id": r["exercise_id"],
                 "type": r["type"], "difficulty": r["difficulty"], "correct": bool(r["correct"]),
                 "before": r["mastery_before"], "after": r["mastery_after"], "hinted": bool(r["hinted"]),
                 "path_id": self.path_id}
                for r in rows]

    # --- ghi ----------------------------------------------------------------
    def hint(self) -> None:
        """Đánh dấu người học đã xin gợi ý cho bài đang chờ (MR6): lần nộp bài này cập nhật giảm trọng số."""
        if self.status != "active" or self.pending[0] is None or self.reviewing:
            raise RuntimeError("Không có bài nào đang chờ trả lời")
        if not self.hinted:
            self.hinted = True
            self._save()

    def next(self) -> None:
        """Người học xem xong kết quả bài vừa nộp (MR6): sang bài kế tiếp (hoặc bảng tổng kết nếu đã xong)."""
        if self.reviewing:
            self.reviewing = False
            self._save()

    def submit(self, answer) -> dict:
        if self.status != "active" or self.pending[0] is None:
            raise RuntimeError(f"Lộ trình {self.path_id} đã kết thúc")
        ex_id, kc, agent = self.pending                    # đang xem kết quả bài trước: nộp tiếp coi như đã next()
        r = submit_attempt(self.con, self.user_id, ex_id, answer, agent=agent, path_id=self.path_id,
                           step=self.step + 1, params=self.cfg["bkt"], hinted=self.hinted,
                           hint_weight=(self.cfg.get("chat") or {}).get("hint_weight", 1.0))
        self.state.record(kc, r["after"] - r["before"])
        self.step += 1
        self.reviewing, self.hinted = True, False
        if self.step >= self.k:
            self.status, self.pending = "done", (None, None, None)
            self._save()
        else:
            self._advance()
        return self.last_feedback()

    def _advance(self) -> None:
        """Chọn bài kế tiếp (hoặc kết thúc) rồi lưu trạng thái."""
        p = self.cfg["planner"]
        self.state.seen = {**_seen(self.con, self.user_id), **_reserved(self.con, self.user_id)}
        rng = random.Random(f"{self.seed}:{self.path_id}:{self.step + 1}")
        mastery = get_mastery(self.con, self.user_id)
        self.state.correct = correct_counts(self.con, self.user_id)
        if p.get("policy", "knowlp") == "knowlp_g":    # cải tiến (khối improve): không dừng ở θ, chạy đủ k bài
            try:
                nxt = next_step_g(mastery, self.goal_criteria, self.graph, self.bank, self.state.seen, self.cfg, rng)
                self.state.current = nxt[0]
            except RuntimeError:                       # KC được chọn không có bài nào: kết thúc chặng sớm
                nxt = None
        else:
            nxt = next_step(self.state, mastery, self.graph, self.bank,
                            self.cfg["mastery"]["theta"], p["theta_pre"], rng, s_cfg=p)
        if nxt is None:
            self.status, self.pending = "done", (None, None, None)
        else:
            kc, ex, agent = nxt
            own = pick_own(self.con, self.user_id, kc, mastery.get(kc, 0.5), self.state.seen, rng)
            if own is not None:                        # planner giữ quyết định KC; bài: ưu tiên lỗi của chính người học
                ex = own
            self.pending = (ex["id"], kc, agent)
        self._save()

    def _save(self) -> None:
        with self.con:
            self.con.execute(
                "UPDATE path SET status = ?, step = ?, state = ?, pending_exercise_id = ?, pending_kc = ?, "
                "pending_agent = ?, updated_at = datetime('now') WHERE id = ?",
                (self.status, self.step,
                 _dump_state(self.state, self.goal_criteria, {"reviewing": self.reviewing, "hinted": self.hinted}),
                 *self.pending, self.path_id))
