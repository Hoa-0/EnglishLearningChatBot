"""Thông tin chung: cấu hình hiển thị, hồ sơ hiện tại, danh sách hồ sơ, đề bài."""
import sqlite3

from fastapi import APIRouter, Depends

from server.analysis import cefr_model
from server.deps import get_con, get_serve, get_settings, get_user, prompts
from server.labels import CRIT_VI, card
from src import journey
from src.bkt.evidence import correct_counts
from src.bkt.store import get_mastery
from src.personal import profile, review
from src.config import ROOT, load_analysis, load_criteria, load_kcs
from src.prompts import INSTRUCTION
from src.ui_labels import kc_level
from src.vocab import cards as vocab_cards

router = APIRouter(prefix="/api")


@router.get("/meta")
def meta(settings: dict = Depends(get_settings), serve=Depends(get_serve)):
    ui = settings["ui"]
    return {"app": {"policy": settings["planner"].get("policy", "knowlp"),
                    "path_length": settings["planner"]["path_length"],
                    "hint_weight": settings["chat"]["hint_weight"]},
            "criteria": [{"code": c, "label": CRIT_VI[c]} for c in load_criteria()],
            "kcs": [card(k["code"], None, ui) for k in load_kcs()],
            "ui": ui,
            "serve": {"configured": serve is not None, "url": serve.url if serve else None},
            "analysis": {"stats_help": load_analysis()["stats_help"], "cefr_test": cefr_test(),
                         "drill_length": settings["analysis"]["drill_length"]}}


def cefr_test() -> dict | None:
    """Số liệu thử nghiệm của mô hình CEFR trên bài >= 150 từ (trang Giới thiệu, chú thích ước lượng)."""
    m = cefr_model()
    return m.test if m else None


def _is_demo(con: sqlite3.Connection, user: str) -> bool:
    row = con.execute("SELECT demo FROM profile WHERE user_id = ?", (user,)).fetchone()
    return bool(row and row[0])


@router.get("/me")
def me(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
       settings: dict = Depends(get_settings)):
    correct = correct_counts(con, user)
    mastery = {k: {"p": p, **kc_level(p, correct.get(k, 0), settings)} for k, p in get_mastery(con, user).items()}
    st = journey.stages(con, user, settings=settings)
    stage = None
    if st:
        last = st[-1]
        stage = {"index": last["index"], "done_steps": len(last["steps"]), "k": last["k"], "status": last["status"]}
    n = con.execute("SELECT COUNT(*) FROM essay WHERE user_id = ?", (user,)).fetchone()[0]
    due = review.due_kcs(con, user, int(settings["personal"]["review"]["max_kcs"]))
    return {"user": user, "phase": journey.phase(con, user), "mastery": mastery, "stage": stage,
            "essay_count": n, "demo": _is_demo(con, user), "placement": profile.placement_state(con, user),
            "review_due": len(due), "words_due": vocab_cards.count_due(con, user)}


@router.get("/users")
def users(con: sqlite3.Connection = Depends(get_con)):
    names = [r[0] for r in con.execute(
        "SELECT user_id FROM essay GROUP BY user_id ORDER BY MAX(id) DESC")]
    return {"users": [{"name": n, "demo": _is_demo(con, n)} for n in names]}


@router.get("/prompts")
def get_prompts(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con)):
    ps = list(prompts())
    return {"prompts": ps, "suggested": journey.next_prompt(con, user, ps), "instruction": INSTRUCTION}


@router.get("/about")
def about():
    """Nguồn dữ liệu và giấy phép (SOURCES.md) cho trang Giới thiệu; không cần hồ sơ hay DB."""
    path = ROOT / "SOURCES.md"
    return {"sources_md": path.read_text(encoding="utf-8") if path.exists() else "", "instruction": INSTRUCTION}
