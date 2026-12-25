"""Luyện ngữ pháp theo điểm: danh sách KC ngữ pháp → điểm (số bài trong kho, thống kê), chi tiết điểm, mở lượt
luyện thêm theo điểm; "Hôm nay nên làm" cho trang chủ. Điểm chưa kiểm tay không trả quy tắc/ví dụ."""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from server.deps import get_con, get_settings, get_user
from server.locks import user_lock
from src.bkt.evidence import correct_counts
from src.bkt.store import get_mastery
from src.drill import DrillSession
from src.grammar.points import load_points, points_by_id, points_of
from src.grammar.stats import point_stats
from src.grammar.today import _label, today_items
from src.kb.store import reviewed_kcs
from src.ui_labels import kc_level

router = APIRouter(prefix="/api")
_EMPTY = {"n": 0, "correct": 0, "recent_n": 0, "recent_correct": 0}


def _point(p: dict, exercises: int, st: dict | None, full: bool = False) -> dict:
    out = {"id": p["id"], "kc": p["kc"], "name_vi": p["name_vi"], "exercises": exercises, "reviewed": p["reviewed"],
           **(st or _EMPTY)}
    if full and p["reviewed"]:
        out.update(rule_vi=p["rule_vi"], examples=p["examples"])
    return out


def _counts(con) -> dict[str, int]:
    return dict(con.execute("SELECT point, COUNT(*) FROM exercise_point GROUP BY point").fetchall())


@router.get("/grammar/points")
def points(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
           settings: dict = Depends(get_settings)):
    gp = settings["grammar_points"]
    counts, stats, mastery = _counts(con), point_stats(con, user, int(gp["recent"])), get_mastery(con, user)
    correct = correct_counts(con, user)
    kcs = []
    for kc in gp["kcs"]:
        p = mastery.get(kc)
        kcs.append({"kc": kc, "label": _label(kc), "mastery": p, "level": kc_level(p, correct.get(kc, 0), settings) if p is not None else None,
                    "points": [_point(x, counts.get(x["id"], 0), stats.get(x["id"])) for x in points_of(kc)]})
    have = reviewed_kcs(con)
    other = [k for k in ("K1", "K2", "K7", "K11", "K12") if k in have]
    return {"kcs": kcs, "other_kcs": other}


@router.get("/grammar/points/{point_id}")
def point(point_id: str, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
          settings: dict = Depends(get_settings)):
    p = points_by_id().get(point_id)
    if p is None:
        raise HTTPException(404, "Không có điểm ngữ pháp này.")
    st = point_stats(con, user, int(settings["grammar_points"]["recent"])).get(point_id)
    mastery = get_mastery(con, user).get(p["kc"])
    return {**_point(p, _counts(con).get(point_id, 0), st, full=True), "kc_label": _label(p["kc"]),
            "mastery": mastery,
            "level": kc_level(mastery, correct_counts(con, user).get(p["kc"], 0), settings) if mastery is not None else None}


@router.post("/grammar/points/{point_id}/practice", status_code=201)
def practice(point_id: str, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
             settings: dict = Depends(get_settings)):
    p = points_by_id().get(point_id)
    if p is None:
        raise HTTPException(404, "Không có điểm ngữ pháp này.")
    with user_lock(user):
        try:
            d = DrillSession.start(con, user, p["kc"], settings=settings, point=point_id)
        except ValueError as e:
            raise HTTPException(409, str(e))
    names = {x["id"]: x["name_vi"] for x in load_points()["points"]}
    return {"drill": {"id": d.id, "kc": d.kc, "status": d.status, "step": d.step, "k": d.k, "point": d.point,
                      "point_name": names.get(d.point) if d.point else None}, "resumed": d.resumed}


@router.get("/today")
def today(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
          settings: dict = Depends(get_settings)):
    return {"items": today_items(con, user, settings)}
