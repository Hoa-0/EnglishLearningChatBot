"""Sinh lộ trình bài tập từng bước (ngày 6): P-Agent chọn KC, D-Agent chọn bài, BKT cập nhật sau mỗi bài.

    run_path(con, user_id, answer_fn)   # answer_fn(bài) -> câu trả lời; ghi attempt + mastery vào DB
Dừng khi đủ planner.path_length bài hoặc mọi KC mục tiêu đạt θ.
"""
import random
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable

from src.kc.graph import SkillGraph
from src.planner.agents import start_node


class ExerciseBank:
    """Chỉ giữ id, KC, độ khó, dạng bài (đủ cho D-Agent và bộ mô phỏng); nội dung bài đọc từ DB khi cần.
    Bài của mỗi KC được nhóm theo mức độ khó để D-Agent (`pick`) không phải duyệt hàng nghìn bài mỗi bước."""

    def __init__(self, rows: list[dict]):
        self.by_kc: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            self.by_kc[r["kc"]].append({"id": r["id"], "kc": r["kc"], "difficulty": float(r["difficulty"]),
                                        "type": r.get("type")})
        # KC -> [(độ khó, [bài...])], sắp theo độ khó
        self.levels: dict[str, list[tuple[float, list[dict]]]] = {}
        for kc, exs in self.by_kc.items():
            groups: dict[float, list[dict]] = defaultdict(list)
            for e in exs:
                groups[e["difficulty"]].append(e)
            self.levels[kc] = sorted(groups.items())

    @classmethod
    def from_db(cls, con: sqlite3.Connection) -> "ExerciseBank":
        """Chỉ bài trong kho (bài từ lỗi cá nhân của từng người không vào kho chung hay bộ mô phỏng)."""
        owned = "owner_user_id" in {r[1] for r in con.execute("PRAGMA table_info(exercise)")}   # DB chưa migrate (script)
        where = "WHERE +owner_user_id IS NULL " if owned else ""   # "+": quét theo id, không qua idx_exercise_owner
        return cls([dict(r) for r in con.execute(f"SELECT id, kc, difficulty, type FROM exercise {where}ORDER BY id")])

    def candidates(self, kc: str) -> list[dict]:
        return self.by_kc.get(kc, [])

    def pick(self, kc: str, mk: float, seen: dict[int, int], rng: random.Random) -> dict | None:
        """D-Agent, cùng quy tắc với agents.pick_exercise: bài chưa làm có |độ khó − mastery| nhỏ nhất
        (hòa giữa các bài/mức: chọn đều ngẫu nhiên); làm hết thì lấy bài làm lâu nhất."""
        levels = self.levels.get(kc)
        if not levels:
            return None
        # gom các mức theo khoảng cách tới mastery (hai mức cách đều thì cùng một nhóm)
        groups: dict[float, list[dict]] = defaultdict(list)
        for d, exs in levels:
            groups[round(abs(d - mk), 9)].extend(exs)
        for _, pool in sorted(groups.items()):
            for _ in range(50):          # thường gần như mọi bài chưa làm: lấy mẫu loại bỏ thay vì duyệt hết
                e = pool[rng.randrange(len(pool))]
                if e["id"] not in seen:
                    return e
            unseen = [e for e in pool if e["id"] not in seen]
            if unseen:
                return rng.choice(unseen)
        return min(self.by_kc[kc], key=lambda e: seen[e["id"]])


@dataclass
class PathState:
    goals: list[str]
    current: str | None = None                              # KC của P-Agent (nhánh S không đổi giá trị này)
    seen: dict[int, int] = field(default_factory=dict)     # id bài -> thứ tự lần làm gần nhất
    gains: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))  # mức tăng theo KC
    detour: list[str] = field(default_factory=list)        # các bước S còn lại của nhánh đang chạy
    s_used: set[str] = field(default_factory=set)          # KC đã có nhánh S trong lộ trình này
    correct: dict[str, int] = field(default_factory=dict)  # số câu đúng không gợi ý theo KC
    min_correct: int = 0                                   # KC mục tiêu xong khi >= θ VÀ đủ chừng này câu đúng

    def goal_done(self, kc: str, mastery: dict[str, float], theta: float) -> bool:
        return mastery[kc] >= theta and self.correct.get(kc, 0) >= self.min_correct

    def open_goals(self, mastery: dict[str, float], theta: float) -> list[str]:
        return [g for g in self.goals if not self.goal_done(g, mastery, theta)]

    def kc_done(self, kc: str, mastery: dict[str, float], theta: float, theta_pre: float) -> bool:
        """KC hiện tại đủ để rời: KC mục tiêu cần vững (θ + đủ câu đúng), KC tiên quyết cần θ_pre."""
        return self.goal_done(kc, mastery, theta) if kc in self.goals else mastery[kc] >= theta_pre

    def record(self, kc: str, gain: float) -> None:
        self.gains[kc].append(gain)

    def stuck(self, kc: str, tau: float, window: int) -> bool:
        """`window` lần liên tiếp gần nhất trên KC đều tăng < τ (giảm cũng tính là tắc)."""
        g = self.gains.get(kc, [])
        return len(g) >= window and all(x < tau for x in g[-window:])


def next_step(state: PathState, mastery: dict[str, float], graph: SkillGraph, bank: ExerciseBank,
              theta: float, theta_pre: float, rng: random.Random,
              s_cfg: dict | None = None) -> tuple[str, dict, str] | None:
    """(KC, bài, tác tử) cho bước kế tiếp, hoặc None khi mọi KC mục tiêu đã vững (>= θ và đủ
    state.min_correct câu đúng không gợi ý).
    S-Agent (khi s_cfg có use_s_agent): KC hiện tại tắc (stuck_window lần tăng < τ) -> chèn detour_len bài
    của KC tương đồng có mastery thấp nhất rồi quay lại; không lồng nhánh, tối đa 1 nhánh mỗi KC/lộ trình.
    P-Agent: giữ KC hiện tại cho đến khi đủ — KC mục tiêu cần vững, KC tiên quyết cần θ_pre; sau đó chọn
    mục tiêu có mastery thấp nhất và lần ngược qua các tiên quyết < θ_pre."""
    open_goals = state.open_goals(mastery, theta)
    if not open_goals:
        return None
    k = state.current

    if (not state.detour and s_cfg and s_cfg.get("use_s_agent") and k is not None
            and not state.kc_done(k, mastery, theta, theta_pre) and k not in state.s_used
            and state.stuck(k, s_cfg["tau"], s_cfg["stuck_window"])):
        sims = sorted(graph.similar(k), key=lambda j: (mastery[j], j))
        if sims:
            state.s_used.add(k)
            state.detour = [sims[0]] * s_cfg["detour_len"]
    if state.detour:
        kc, agent = state.detour.pop(0), "S"
    else:
        if k is None or state.kc_done(k, mastery, theta, theta_pre):
            goal = min(open_goals, key=lambda g: (mastery[g], g))
            k = start_node(goal, mastery, graph, theta_pre)
        state.current, kc, agent = k, k, "P"
    ex = bank.pick(kc, mastery[kc], state.seen, rng)
    if ex is None:
        raise RuntimeError(f"Kho không có bài nào cho {kc}")
    return kc, ex, agent


def run_path(con: sqlite3.Connection, user_id: str, answer_fn: Callable[[dict], object],
             k: int | None = None, seed: int | None = None, graph: SkillGraph | None = None,
             bank: ExerciseBank | None = None, settings: dict | None = None) -> list[dict]:
    """Chạy trọn một lộ trình mới với hàm trả lời `answer_fn(bài) -> câu trả lời` (người học giả lập).
    Dùng chung PathSession với giao diện nên mọi bước đều được lưu vào DB giống hệt."""
    from src.planner.session import PathSession     # tránh import vòng (session dùng next_step ở đây)
    s = PathSession.start(con, user_id, k=k, seed=seed, graph=graph, bank=bank, settings=settings)
    while (cur := s.current()) is not None:
        s.submit(answer_fn(cur["exercise"]))
    return s.history()
