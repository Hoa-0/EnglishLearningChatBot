"""Dữ liệu cho chế độ chi tiết kỹ thuật: đồ thị tiên quyết / tương đồng của 14 kỹ năng."""
import sqlite3

from fastapi import APIRouter, Depends

from server.deps import get_con, get_settings, get_user
from server.labels import card
from src import journey
from src.bkt.store import get_mastery
from src.config import load_edges, load_kcs

router = APIRouter(prefix="/api/tech")


@router.get("/graph")
def graph(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
          settings: dict = Depends(get_settings)):
    mastery = get_mastery(con, user)
    st = journey.stages(con, user, settings)
    goals = set(st[-1]["goal_kcs"]) if st else set()
    row = con.execute("SELECT pending_kc FROM path WHERE user_id = ? AND status = 'active' ORDER BY rowid DESC "
                      "LIMIT 1", (user,)).fetchone()
    current = row[0] if row else None
    edges = load_edges()
    return {"nodes": [{"code": k["code"], "label": card(k["code"], None, settings["ui"])["label"],
                       "criterion": k["criterion"], "p": mastery.get(k["code"]), "goal": k["code"] in goals,
                       "current": k["code"] == current} for k in load_kcs()],
            "edges": [{"from": a, "to": b, "kind": "prereq"} for a, b in edges.get("prerequisite", [])]
            + [{"from": a, "to": b, "kind": "similar"} for a, b in edges.get("similar", [])]}
