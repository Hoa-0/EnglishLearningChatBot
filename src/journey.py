"""Hành trình luyện theo chặng (giao diện web, 2026-12-17).

Một chặng = một lộ trình `PathSession` (path_length bài, chính sách trong settings). Hết chặng → bài viết
kiểm tra theo đề mới, lưu `essay` với `init=False` (mastery cộng dồn) và `path_id` = chặng vừa xong. Chặng sau
lấy mục tiêu từ bài viết mới nhất (`_latest_scores`).

    phase(con, user)            no_essay | practice | reviewing | checkpoint_due | ready
    start_stage(con, user)      mở chặng mới (chỉ khi ready)
    save_checkpoint(...)        lưu bài viết kiểm tra (chỉ khi checkpoint_due)
"""
import json
import sqlite3

from src.bkt.store import save_diagnosis
from src.config import load_criteria
from src.planner.metrics import e_p
from src.planner.session import PathSession


def _paths(con: sqlite3.Connection, user_id: str) -> list[sqlite3.Row]:
    return con.execute("SELECT * FROM path WHERE user_id = ? ORDER BY rowid", (user_id,)).fetchall()


def _checkpoint_id(con: sqlite3.Connection, path_id: str) -> int | None:
    row = con.execute("SELECT id FROM essay WHERE path_id = ? ORDER BY id LIMIT 1", (path_id,)).fetchone()
    return row[0] if row else None


def _essay_count(con: sqlite3.Connection, user_id: str) -> int:
    return con.execute("SELECT COUNT(*) FROM essay WHERE user_id = ?", (user_id,)).fetchone()[0]


def phase(con: sqlite3.Connection, user_id: str) -> str:
    if _essay_count(con, user_id) == 0:
        return "no_essay"
    paths = _paths(con, user_id)
    if not paths:
        return "ready"
    last = paths[-1]
    if last["status"] == "active":
        return "reviewing" if json.loads(last["state"]).get("reviewing") else "practice"
    return "ready" if _checkpoint_id(con, last["id"]) is not None else "checkpoint_due"


def _start_essay_id(con: sqlite3.Connection, user_id: str, paths: list[sqlite3.Row], i: int) -> int | None:
    """Bài viết mở đầu chặng i (0-based): bài kiểm tra của chặng trước, hoặc bài chẩn đoán mới nhất với chặng 1."""
    if i > 0:
        return _checkpoint_id(con, paths[i - 1]["id"])
    row = con.execute("SELECT MAX(id) FROM essay WHERE user_id = ? AND path_id IS NULL", (user_id,)).fetchone()
    return row[0]


def stages(con: sqlite3.Connection, user_id: str, settings: dict | None = None) -> list[dict]:
    paths = _paths(con, user_id)
    out = []
    for i, row in enumerate(paths):
        s = PathSession(con, row, settings=settings)
        out.append({"index": i + 1, "path_id": row["id"], "status": row["status"],
                    "goal_criteria": s.goal_criteria, "goal_kcs": list(s.state.goals),
                    "steps": s.history(), "k": row["k"],
                    "start_essay_id": _start_essay_id(con, user_id, paths, i),
                    "checkpoint_essay_id": _checkpoint_id(con, row["id"])})
    return out


def start_stage(con: sqlite3.Connection, user_id: str, bank=None, settings=None) -> PathSession:
    ph = phase(con, user_id)
    if ph != "ready":
        msg = {"no_essay": "Hãy viết bài đầu tiên trước khi bắt đầu chặng.",
               "checkpoint_due": "Hãy viết bài kiểm tra của chặng vừa xong trước khi mở chặng mới."}
        raise ValueError(msg.get(ph, "Đang trong một chặng, hãy làm xong các bài luyện."))
    return PathSession.start(con, user_id, bank=bank, settings=settings)


def next_prompt(con: sqlite3.Connection, user_id: str, prompts: list[str]) -> str:
    """Đề đầu tiên chưa dùng; dùng hết thì đề ít dùng nhất (hòa thì theo thứ tự danh sách)."""
    used = dict(con.execute("SELECT prompt, COUNT(*) FROM essay WHERE user_id = ? GROUP BY prompt", (user_id,)))
    return min(prompts, key=lambda p: (used.get(p, 0), prompts.index(p)))


def save_checkpoint(con: sqlite3.Connection, user_id: str, text: str, scores: dict[str, float], prompt: str,
                    diag: dict | None = None) -> int:
    if phase(con, user_id) != "checkpoint_due":
        raise ValueError("Chưa đến lúc viết bài kiểm tra: hãy làm xong chặng hiện tại.")
    path_id = _paths(con, user_id)[-1]["id"]
    eid, _ = save_diagnosis(con, user_id, text, scores, prompt=prompt, round_=1 + _essay_count(con, user_id),
                            init=False, diag=diag, path_id=path_id)
    return eid


def _scores(con: sqlite3.Connection, essay_id: int | None) -> dict[str, float] | None:
    if essay_id is None:
        return None
    row = con.execute("SELECT * FROM essay WHERE id = ?", (essay_id,)).fetchone()
    return {c: row[c] for c in load_criteria()} if row else None


def stage_progress(con: sqlite3.Connection, path_id: str) -> dict:
    """Điểm bài viết đầu chặng (before), bài kiểm tra cuối chặng (after) và E_p trên tiêu chí mục tiêu."""
    row = con.execute("SELECT * FROM path WHERE id = ?", (path_id,)).fetchone()
    if row is None:
        raise ValueError(f"Không có chặng {path_id}")
    paths = _paths(con, row["user_id"])
    i = [p["id"] for p in paths].index(path_id)
    before = _scores(con, _start_essay_id(con, row["user_id"], paths, i))
    after = _scores(con, _checkpoint_id(con, path_id))
    goals = json.loads(row["state"])["goal_criteria"]
    return {"e_p": e_p(before, after, goals) if before and after else None, "before": before, "after": after}
