"""Lượt học một nhóm từ: items_per_session câu chọn nghĩa / điền từ, mỗi câu cập nhật mức nắm vững BKT của nhóm.

Kế hoạch lập lúc bắt đầu: từ chưa từng làm đúng trước, xen kẽ chọn nghĩa / điền từ (từ không có câu ví dụ → chọn
nghĩa); nhóm ít từ thì lặp lại với dạng còn lại. Câu được sinh một lần và lưu ở `pending` (có đáp án, chỉ phần
không có đáp án được trả ra). Câu đã nộp giữ đến khi gọi next(); nộp lại trả phản hồi cũ, không ghi thêm.
Làm sai → thẻ của từ về hộp 1 (hạn ngày mai). Không ghi vào bảng kc / exercise / attempt.
"""
import json
import random
import sqlite3
import uuid

from src import clock
from src.bkt.model import bkt_update
from src.vocab import cards
from src.vocab.groups import get_group
from src.vocab.items import fill_item, grade_item, meaning_item, public


def get_group_mastery(con: sqlite3.Connection, user_id: str) -> dict[str, float]:
    return dict(con.execute("SELECT group_id, p FROM vocab_mastery WHERE user_id = ?", (user_id,)).fetchall())


def group_mastery(con: sqlite3.Connection, user_id: str, group_id: str, init: float) -> float:
    r = con.execute("SELECT p FROM vocab_mastery WHERE user_id = ? AND group_id = ?", (user_id, group_id)).fetchone()
    return r[0] if r else init


def correct_words(con: sqlite3.Connection, user_id: str) -> set[str]:
    """Các từ người học đã làm đúng ít nhất một lần (bất kể nhóm lúc làm)."""
    return {r[0] for r in con.execute("SELECT DISTINCT word FROM vocab_attempt WHERE user_id = ? AND correct = 1",
                                      (user_id,))}


def group_status(con: sqlite3.Connection, user_id: str, group: dict, settings: dict,
                 mastery: dict[str, float] | None = None, correct: set[str] | None = None) -> dict:
    """Nhóm "vững" khi mastery BKT của nhóm >= θ VÀ đã làm đúng ít nhất vocab.mastered_min_words từ khác nhau
    (nhóm ít từ hơn: đúng hết). BKT theo nhóm tăng rất nhanh sau vài câu đúng, nên cần điều kiện thứ hai."""
    m = get_group_mastery(con, user_id) if mastery is None else mastery
    ok = correct_words(con, user_id) if correct is None else correct
    p = m.get(group["id"])
    n = sum(1 for w in group["words"] if w in ok)
    need = min(int(settings["vocab"]["mastered_min_words"]), len(group["words"]))
    return {"mastery": p, "mastered": p is not None and p >= settings["mastery"]["theta"] and n >= need,
            "correct_words": n, "need_words": need}


def _plan(con, user_id: str, group: dict, k: int) -> list[list[str]]:
    words = group["words"]
    q = ",".join("?" * len(words))
    learned = {r[0] for r in con.execute(
        f"SELECT DISTINCT word FROM vocab_attempt WHERE user_id = ? AND correct = 1 AND word IN ({q})",
        (user_id, *words))}
    with_ex = {r[0] for r in con.execute(f"SELECT DISTINCT word FROM vocab_example WHERE word IN ({q})", words)}
    order = [w for w in words if w not in learned] + [w for w in words if w in learned]
    plan = []
    for i in range(k):
        w = order[i % len(order)]
        first = "meaning" if (i % len(order)) % 2 == 0 else "fill"
        kind = first if i < len(order) else ("fill" if first == "meaning" else "meaning")
        plan.append([w, kind if (kind == "meaning" or w in with_ex) else "meaning"])
    return plan


class VocabSession:
    def __init__(self, con: sqlite3.Connection, row, settings: dict):
        self.con, self.settings = con, settings
        self.cfg = settings["vocab"]
        self.id, self.user_id, self.group_id = row["id"], row["user_id"], row["group_id"]
        self.status, self.step, self.k = row["status"], row["step"], row["k"]
        self.state = json.loads(row["state"])
        self.pending = json.loads(row["pending"]) if row["pending"] else None

    @classmethod
    def _get(cls, con, sid, settings):
        row = con.execute("SELECT * FROM vocab_session WHERE id = ?", (sid,)).fetchone()
        return cls(con, row, settings) if row else None

    @classmethod
    def load(cls, con: sqlite3.Connection, user_id: str, settings: dict) -> "VocabSession | None":
        row = con.execute("SELECT * FROM vocab_session WHERE user_id = ? AND status = 'active' "
                          "ORDER BY created_at DESC, rowid DESC LIMIT 1", (user_id,)).fetchone()
        return cls(con, row, settings) if row else None

    @classmethod
    def start(cls, con: sqlite3.Connection, user_id: str, group: dict, settings: dict) -> "VocabSession":
        cfg = settings["vocab"]
        k = min(int(cfg["items_per_session"]), 2 * len(group["words"]))
        sid = uuid.uuid4().hex[:16]
        state = {"plan": _plan(con, user_id, group, k), "last": None}
        with con:
            con.execute("UPDATE vocab_session SET status = 'done' WHERE user_id = ? AND status = 'active'", (user_id,))
            con.execute("INSERT INTO vocab_session(id, user_id, group_id, status, step, k, state, created_at) "
                        "VALUES (?,?,?,'active',0,?,?,?)", (sid, user_id, group["id"], k, json.dumps(state),
                                                            clock.now()))
        return cls._get(con, sid, settings)

    # --- trạng thái -----------------------------------------------------------------------------------------------
    def _save(self) -> None:
        self.con.execute("UPDATE vocab_session SET status = ?, step = ?, state = ?, pending = ? WHERE id = ?",
                         (self.status, self.step, json.dumps(self.state, ensure_ascii=False),
                          json.dumps(self.pending, ensure_ascii=False) if self.pending else None, self.id))

    def _reviewing(self) -> bool:
        last = self.state.get("last")
        return bool(last) and last["step"] == self.step

    def pending_item(self) -> dict | None:
        """Câu đang chờ, gồm cả đáp án (chỉ dùng phía máy chủ và trong test)."""
        return self.pending

    def current(self) -> dict | None:
        if self.status != "active" or self.step >= self.k:
            return None
        if self.pending is None:
            word, kind = self.state["plan"][self.step]
            rng = random.Random(f"{self.id}:{self.step}")
            item = fill_item(self.con, word, rng) if kind == "fill" else None
            self.pending = item or meaning_item(self.con, word, rng, self.cfg["levels"])
            with self.con:
                self._save()
        return {"step": self.step, "k": self.k, "item": public(self.pending), "reviewing": self._reviewing()}

    def last_feedback(self) -> dict | None:
        return self.state["last"] if self._reviewing() else None

    # --- thao tác ---------------------------------------------------------------------------------------------------
    def submit(self, answer) -> dict:
        if self._reviewing():
            return self.state["last"]
        if self.current() is None:
            raise ValueError("Lượt học đã kết thúc.")
        item = self.pending
        correct = grade_item(item, answer)
        init = float(self.cfg["init_mastery"])
        intervals = self.settings["personal"]["review"]["intervals_days"]
        with self.con:
            before = group_mastery(self.con, self.user_id, self.group_id, init)
            after = bkt_update(before, correct, item["type"], self.settings["bkt"])
            self.con.execute("INSERT INTO vocab_mastery(user_id, group_id, p, updated_at) VALUES (?,?,?,?) "
                             "ON CONFLICT(user_id, group_id) DO UPDATE SET p = excluded.p, "
                             "updated_at = excluded.updated_at", (self.user_id, self.group_id, after, clock.now()))
            self.con.execute("INSERT INTO vocab_attempt(user_id, session_id, group_id, word, kind, answer, correct, "
                             "mastery_before, mastery_after, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (self.user_id, self.id, self.group_id, item["word"], item["kind"],
                              json.dumps(answer, ensure_ascii=False), int(correct), before, after, clock.now()))
            if not correct:
                cards.reset(self.con, self.user_id, item["word"], intervals)
            if item["type"] == "mcq4":
                ok = isinstance(answer, int) and not isinstance(answer, bool) and 0 <= answer < len(item["options"])
                yours, key = (item["options"][answer] if ok else None), item["answer"]
            else:
                yours, key = (str(answer) if answer is not None else None), item["answer"][0]
            fb = {"step": self.step, "correct": correct, "word": item["word"], "kind": item["kind"],
                  "your_answer": yours, "key": key, "before": before, "after": after, "item": public(item)}
            self.state["last"] = fb
            self._save()
        return fb

    def next(self) -> None:
        if not self._reviewing():
            raise ValueError("Hãy nộp câu hiện tại trước.")
        self.step += 1
        self.pending = None
        if self.step >= self.k:
            self.status = "done"
        with self.con:
            self._save()

    def summary(self) -> dict:
        rows = self.con.execute("SELECT correct, mastery_before, mastery_after FROM vocab_attempt "
                                "WHERE session_id = ? ORDER BY id", (self.id,)).fetchall()
        before = rows[0][1] if rows else None
        after = rows[-1][2] if rows else None
        g = get_group(self.con, self.group_id, int(self.cfg["group_size"]), self.cfg["levels"])
        st = group_status(self.con, self.user_id, g, self.settings) if g else None
        return {"group_id": self.group_id, "n": len(rows), "correct": sum(r[0] for r in rows), "before": before,
                "after": after, "mastered": bool(st and st["mastered"]),
                "correct_words": st["correct_words"] if st else None, "need_words": st["need_words"] if st else None}
