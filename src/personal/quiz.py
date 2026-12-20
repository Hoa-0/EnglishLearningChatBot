"""Bài kiểm tra đầu vào và lượt ôn: chuỗi câu hỏi ngoài chặng, mỗi câu là một attempt cập nhật BKT (kind = loại quiz).

Bài kiểm tra đầu vào: mỗi KC một câu (theo mã KC), câu thêm cho KC có kết quả trái với mastery ban đầu; độ khó theo một
thang chung (đúng +step, sai −step). Kết thúc ghi cấp ngữ pháp vào learner_profile.
Lượt ôn: các KC đến hạn, mỗi KC vài câu (bài cá nhân trước); đúng hết → lên hộp, sai → về hộp 1.
Bài đang chờ được giữ chỗ (_reserved) để chặng và luyện thêm không chọn trùng.
"""
import json
import random
import sqlite3

from src.bkt.store import get_mastery, load_exercise, submit_attempt
from src.config import load_settings
from src.drill import ambiguous_ids
from src.personal import profile, review
from src.personal.own_exercises import pick_own
from src.planner.path import ExerciseBank
from src.planner.session import _reserved, _seen


def _kc_order(kcs) -> list[str]:
    return sorted(kcs, key=lambda k: int(k[1:]))


class QuizSession:
    def __init__(self, con, row, bank: ExerciseBank | None = None, settings: dict | None = None):
        self.con, self.cfg = con, settings or load_settings()
        self._bank = bank
        self.id, self.user_id, self.kind = row["id"], row["user_id"], row["kind"]
        self.status, self.step, self.k = row["status"], row["step"], row["k"]
        self.state = json.loads(row["state"])
        self.pending, self.reviewing = row["pending_exercise_id"], bool(row["reviewing"])

    @property
    def bank(self) -> ExerciseBank:
        if self._bank is None:
            self._bank = ExerciseBank.from_db(self.con)
        return self._bank

    # --- tạo / nạp ----------------------------------------------------------
    @classmethod
    def load(cls, con, user_id, kind, bank=None, settings=None) -> "QuizSession | None":
        row = con.execute("SELECT * FROM quiz WHERE user_id = ? AND kind = ? ORDER BY rowid DESC LIMIT 1",
                          (user_id, kind)).fetchone()
        return cls(con, row, bank, settings) if row else None

    @classmethod
    def start(cls, con, user_id, kind, settings=None, bank=None) -> "QuizSession":
        existing = cls.load(con, user_id, kind, bank, settings)
        if existing and existing.status == "active":
            return existing
        cfg = settings or load_settings()
        mastery = get_mastery(con, user_id)
        if not mastery:
            raise ValueError("Hãy viết bài viết đầu tiên trước.")
        if kind == "placement":
            if profile.placement_state(con, user_id) == "done":
                raise ValueError("Bạn đã làm bài kiểm tra đầu vào.")
            p = cfg["personal"]["placement"]
            start = p["start_difficulty"]
            ladder = float(start) if start is not None else sum(mastery.values()) / len(mastery)
            state = {"ladder": ladder, "m0": mastery, "queue": _kc_order(mastery), "asked": [], "attempts": [],
                     "extra": max(int(p["items"]) - len(mastery), 0)}
            k = int(p["items"])
        else:
            r = cfg["personal"]["review"]
            kcs = review.due_kcs(con, user_id, int(r["max_kcs"]))
            if not kcs:
                raise ValueError("Hôm nay chưa có kỹ năng nào đến hạn ôn.")
            per = int(r["items_per_kc"])
            state = {"queue": [kc for kc in kcs for _ in range(per)], "per_kc": per, "results": {}, "asked": [],
                     "attempts": []}
            k = len(state["queue"])
        n = con.execute("SELECT COUNT(*) FROM quiz WHERE user_id = ?", (user_id,)).fetchone()[0]
        quiz_id = f"{user_id}-q{n + 1}"
        with con:
            con.execute("INSERT INTO quiz(id, user_id, kind, status, step, k, state) VALUES (?,?,?,?,?,?,?)",
                        (quiz_id, user_id, kind, "active", 0, k, json.dumps(state)))
        s = cls(con, con.execute("SELECT * FROM quiz WHERE id = ?", (quiz_id,)).fetchone(), bank, cfg)
        s._advance()
        return s

    # --- đọc ----------------------------------------------------------------
    def current(self) -> dict | None:
        """Câu đang chờ trả lời (không có đáp án trong `exercise` khi trả ra API); None khi đang xem phản hồi hoặc xong."""
        if self.status != "active" or self.pending is None or self.reviewing:
            return None
        return {"step": self.step + 1, "k": self.k, "kc": self.state["asked"][-1],
                "exercise": load_exercise(self.con, self.pending)}

    def _attempts(self) -> list[dict]:
        ids = self.state["attempts"]
        if not ids:
            return []
        rows = {r["id"]: r for r in self.con.execute(
            f"SELECT a.*, e.answer AS key, e.type, e.kc FROM attempt a JOIN exercise e ON e.id = a.exercise_id "
            f"WHERE a.id IN ({','.join('?' * len(ids))})", ids)}
        return [{"exercise_id": rows[i]["exercise_id"], "kc": rows[i]["kc"], "correct": bool(rows[i]["correct"]),
                 "key": json.loads(rows[i]["key"]), "type": rows[i]["type"],
                 "answer": json.loads(rows[i]["answer"]) if rows[i]["answer"] is not None else None,
                 "before": rows[i]["mastery_before"], "after": rows[i]["mastery_after"],
                 "exercise": load_exercise(self.con, rows[i]["exercise_id"]), "step": n + 1, "hinted": False,
                 "difficulty": load_exercise(self.con, rows[i]["exercise_id"])["difficulty"]}
                for n, i in enumerate(ids) if i in rows]

    def last_feedback(self) -> dict | None:
        h = self._attempts()
        return h[-1] if h else None

    def summary(self) -> dict:
        h = self._attempts()
        out = {"kind": self.kind, "n": len(h), "correct": sum(x["correct"] for x in h)}
        if self.kind == "placement":
            m0 = self.state["m0"]
            now = self.state.get("m_end") or get_mastery(self.con, self.user_id)   # mức lúc làm xong bài kiểm tra
            changed = sorted(m0, key=lambda kc: -abs(now.get(kc, m0[kc]) - m0[kc]))[:3]
            out["changed"] = [{"kc": kc, "before": m0[kc], "after": now.get(kc, m0[kc])} for kc in changed]
            g = profile.get_profile(self.con, self.user_id).get("grammar")
            out["level"] = {"low": g["level_low"], "high": g["level_high"]} if g and g["status"] == "done" else None
        else:
            out["results"] = self.state["results"]
        return out

    # --- ghi ----------------------------------------------------------------
    def submit(self, answer) -> dict:
        if self.status != "active" or self.pending is None or self.reviewing:
            raise RuntimeError("Không có câu nào đang chờ trả lời")
        kc = self.state["asked"][-1]
        r = submit_attempt(self.con, self.user_id, self.pending, answer, step=self.step + 1, params=self.cfg["bkt"],
                           kind=self.kind)
        self.state["attempts"].append(r["attempt_id"])
        self.step += 1
        self.reviewing = True
        if self.kind == "placement":
            st = float(self.cfg["personal"]["placement"]["step"])
            self.state["ladder"] = min(1.0, self.state["ladder"] + st) if r["correct"] else max(0.0, self.state["ladder"] - st)
        else:
            res = self.state["results"].setdefault(kc, [])
            res.append(bool(r["correct"]))
            if len(res) == self.state["per_kc"]:
                with self.con:
                    review.apply_result(self.con, self.user_id, kc, all(res),
                                        self.cfg["personal"]["review"]["intervals_days"])
        self._save()
        return self.last_feedback()

    def next(self) -> None:
        if not self.reviewing:
            return
        self.reviewing = False
        if self.step >= self.k:
            self._finish()
        else:
            self._advance()

    def _finish(self) -> None:
        self.status, self.pending = "done", None
        if self.kind == "placement":
            self.state["m_end"] = get_mastery(self.con, self.user_id)
            n, correct = len(self.state["attempts"]), sum(x["correct"] for x in self._attempts())
            low, high = profile.grammar_band(self.state["ladder"], self.cfg["personal"]["placement"]["cefr_bands"])
            with self.con:
                profile.save_level(self.con, self.user_id, "grammar", low, high,
                                   {"n": n, "correct": correct, "ladder": round(self.state["ladder"], 4)})
        self._save()

    def _next_kc(self) -> str | None:
        if self.state["queue"]:
            return self.state["queue"].pop(0)
        if self.kind != "placement" or self.state["extra"] <= 0:
            return None
        self.state["extra"] -= 1
        m0 = self.state["m0"]
        res = {}
        for a in self._attempts():
            res.setdefault(a["kc"], a["correct"])
        surprising = [kc for kc in _kc_order(res) if (res[kc] and m0[kc] < 0.5) or (not res[kc] and m0[kc] >= 0.5)]
        counts = {kc: self.state["asked"].count(kc) for kc in res}
        pool = [kc for kc in surprising if counts[kc] < 2] or sorted(res, key=lambda kc: (counts[kc], abs(m0[kc] - 0.5)))
        return pool[0] if pool else None

    def _pick(self, kc: str, seen: dict, rng) -> dict | None:
        mastery = get_mastery(self.con, self.user_id)
        if self.kind == "review":
            own = pick_own(self.con, self.user_id, kc, mastery.get(kc, 0.5), seen, rng)
            if own:
                return own
            mk = mastery.get(kc, 0.5)
        else:
            mk = self.state["ladder"]
        ex = self.bank.pick(kc, mk, seen, rng)
        return ex if ex and ex["id"] not in seen else None

    def _advance(self) -> None:
        seen = {**_seen(self.con, self.user_id), **_reserved(self.con, self.user_id)}
        rng = random.Random(f"{self.id}:{self.step + 1}")
        while True:
            kc = self._next_kc()
            if kc is None:
                self.k = self.step
                self._finish()
                return
            amb = ambiguous_ids(self.con, kc)
            ex = self._pick(kc, {**seen, **{i: 10 ** 12 for i in amb}}, rng)
            if ex is None:                                 # KC không còn bài phù hợp: bỏ, bớt một câu
                self.k -= 1
                if self.kind == "review":                  # bỏ cả các câu còn lại của KC này; tính phần đã làm
                    rest = self.state["queue"].count(kc)
                    self.state["queue"] = [x for x in self.state["queue"] if x != kc]
                    self.k -= rest
                    res = self.state["results"].get(kc)
                    iv = self.cfg["personal"]["review"]["intervals_days"]
                    with self.con:
                        if res:
                            review.apply_result(self.con, self.user_id, kc, all(res), iv)
                        else:
                            review.postpone(self.con, self.user_id, kc, iv)
                if self.step >= self.k:
                    self._finish()
                    return
                continue
            self.state["asked"].append(kc)
            self.pending = ex["id"]
            self._save()
            return

    def _save(self) -> None:
        with self.con:
            self.con.execute("UPDATE quiz SET status = ?, step = ?, k = ?, state = ?, pending_exercise_id = ?, "
                             "reviewing = ? WHERE id = ?",
                             (self.status, self.step, self.k, json.dumps(self.state), self.pending,
                              int(self.reviewing), self.id))
