"""Cá nhân hóa: bài kiểm tra đầu vào, lượt ôn (cùng dạng API với luyện thêm), sổ lỗi, tiến bộ."""
import json
import sqlite3
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException

from server.analysis import cefr_model, practice_kcs
from server.deps import get_bank, get_con, get_settings, get_user
from server.exercise_view import point_for, review_base, source_label, type_label
from server.labels import card, kc_card, kcs_by_code
from server.locks import user_lock
from server.schemas import SubmitIn
from src.bkt.evidence import correct_counts, is_mastered
from src.bkt.store import get_mastery, load_diag
from src.chat import templates
from src.chat.context import example_for_kc, exercise_context
from src.config import load_criteria
from src.diagnosis.service import kc_precision
from src.diagnosis.spans import severity
from src.personal import profile, review
from src.personal.errors import error_counts, list_errors
from src.personal.history import history
from src.personal.quiz import QuizSession
from src.vocab.progress import vocab_progress
from server.routers.reading import reading_progress
from server.routers.roleplay import talk_progress

router = APIRouter(prefix="/api")


def _label(kc: str, ui: dict) -> str:
    return card(kc, None, ui)["label"]


# --- bài kiểm tra đầu vào / lượt ôn ---------------------------------------------------------------------------------
def _load(con, user, kind, bank, settings) -> QuizSession | None:
    return QuizSession.load(con, user, kind, bank, settings)


def _mode(q: QuizSession | None) -> str:
    if q is None:
        return "none"
    if q.reviewing:
        return "review"
    return "question" if q.current() else "done"


def _question(q: QuizSession, cur: dict, mastery: dict, ui: dict) -> dict:
    ex = cur["exercise"]
    return {"exercise_id": ex["id"], "step": cur["step"], "type": ex["type"], "type_label": type_label(ex),
            "prompt": ex["prompt"], "options": ex["options"],
            "skill": kc_card(cur["kc"], mastery.get(cur["kc"]), correct_counts(q.con, q.user_id).get(cur["kc"], 0), q.cfg),
            "own": ex.get("owner_user_id") is not None, "source_label": source_label(json.loads(ex["source"] or "{}")),
            "tech": {"kc": cur["kc"], "difficulty": ex["difficulty"], "mastery": mastery.get(cur["kc"]),
                     "ladder": q.state.get("ladder")}}


def _review(con, q: QuizSession, fb: dict, settings: dict) -> dict:
    ex = fb["exercise"]
    ctx = exercise_context(ex, answer=fb["answer"], correct=fb["correct"], kcs=kcs_by_code(), point=point_for(con, ex["id"]),
                           example=example_for_kc(con, ex["kc"], ex["id"], seed=f"{q.id}:{fb['step']}"))
    return {**review_base(con, q.user_id, fb, settings["ui"], settings, q.step >= q.k), "explain": templates.explain(ctx),
            "tech": {"kc": fb["kc"], "difficulty": fb["difficulty"], "before": fb["before"], "after": fb["after"],
                     "bkt": settings["bkt"]}}


def _summary(q: QuizSession, ui: dict) -> dict:
    s = q.summary()
    for c in s.get("changed", []):
        c["label"] = _label(c["kc"], ui)
    if "results" in s:
        s["results"] = [{"kc": kc, "label": _label(kc, ui), "correct": sum(v), "n": len(v)}
                        for kc, v in s["results"].items()]
    return s


def _writing_level(con, user: str, settings: dict) -> None:
    """Cấp viết (khoảng CEFR) của bài viết đầu, ghi khi xong bài kiểm tra đầu vào; bỏ qua nếu chưa có mô hình CEFR."""
    model = cefr_model()
    row = con.execute("SELECT * FROM essay WHERE user_id = ? AND path_id IS NULL ORDER BY id LIMIT 1",
                      (user,)).fetchone()
    if model is None or row is None:
        return
    est = model.estimate({c: row[c] for c in load_criteria()}, row["text"], settings["analysis"]["cefr_interval_mass"])
    with con:
        profile.save_level(con, user, "writing", est["low"], est["high"], {"label": est["label"], "essay_id": row["id"]})


def _quiz_routes(kind: str) -> None:
    @router.post(f"/{kind}/start", status_code=201)
    def start(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con), bank=Depends(get_bank),
              settings: dict = Depends(get_settings)):
        with user_lock(user):
            try:
                q = QuizSession.start(con, user, kind, settings=settings, bank=bank)
            except ValueError as e:
                raise HTTPException(409, str(e))
            return {"quiz_id": q.id, "mode": _mode(q)}

    @router.get(f"/{kind}/current")
    def current(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con), bank=Depends(get_bank),
                settings: dict = Depends(get_settings)):
        ui = settings["ui"]
        q = _load(con, user, kind, bank, settings)
        mode = _mode(q)
        out = {"mode": mode, "quiz_id": q.id if q else None, "question": None, "review": None, "summary": None,
               "progress": {"step": q.step if q else 0, "k": q.k if q else 0}}
        if q is None:
            return out
        if mode == "question":
            out["question"] = _question(q, q.current(), get_mastery(con, user), ui)
        elif mode == "review":
            out["review"] = _review(con, q, q.last_feedback(), settings)
        if q.status == "done":
            out["summary"] = _summary(q, ui)
        return out

    @router.post(f"/{kind}/submit")
    def submit(body: SubmitIn, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
               bank=Depends(get_bank), settings: dict = Depends(get_settings)):
        with user_lock(user):
            q = _load(con, user, kind, bank, settings)
            cur = q.current() if q else None
            if cur is None:
                raise HTTPException(409, "Không có câu nào đang chờ trả lời.")
            if cur["exercise"]["id"] != body.exercise_id:
                raise HTTPException(409, "Câu hỏi đã thay đổi; hãy tải lại trang.")
            try:
                fb = q.submit(body.answer)
            except (TypeError, ValueError, IndexError) as e:
                raise HTTPException(422, f"Câu trả lời không hợp lệ cho dạng bài này ({e}).")
            return _review(con, q, fb, settings)

    @router.post(f"/{kind}/next")
    def next_(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con), bank=Depends(get_bank),
              settings: dict = Depends(get_settings)):
        with user_lock(user):
            q = _load(con, user, kind, bank, settings)
            if q is not None:
                was_active = q.status == "active"
                q.next()
                if kind == "placement" and was_active and q.status == "done":
                    _writing_level(con, user, settings)
            return {"mode": _mode(q)}


_quiz_routes("placement")
_quiz_routes("review")


@router.post("/placement/skip")
def skip(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con)):
    with user_lock(user), con:
        profile.mark_skipped(con, user)
    return {"placement": profile.placement_state(con, user)}


@router.get("/review/status")
def review_status(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
                  settings: dict = Depends(get_settings)):
    ui, r = settings["ui"], settings["personal"]["review"]
    nxt = review.next_review_on(con, user)
    return {"due": [{"kc": kc, "label": _label(kc, ui)} for kc in review.due_kcs(con, user, int(r["max_kcs"]))],
            "next_on": nxt.isoformat() if nxt else None}


# --- sổ lỗi ---------------------------------------------------------------------------------------------------------
@router.get("/mistakes")
def mistakes(kc: str | None = None, source: str | None = None, user: str = Depends(get_user),
             con: sqlite3.Connection = Depends(get_con), settings: dict = Depends(get_settings)):
    ui = settings["ui"]
    items = list_errors(con, user, kc=kc or None, source=source or None)
    counts = error_counts(con, user)
    total = len(list_errors(con, user, limit=10 ** 9))
    return {"items": [{**i, "label": _label(i["kc"], ui)} for i in items], "counts_7d": counts, "total": total,
            "practice_kcs": sorted(practice_kcs(con), key=lambda k: int(k[1:]))}


# --- tiến bộ --------------------------------------------------------------------------------------------------------
def _errors_per_100(diag: dict | None, settings: dict) -> float | None:
    if not diag or not diag.get("n_words"):
        return None
    prec, min_p = kc_precision(settings), settings["diagnosis"]["min_precision"]
    n = sum(severity(e.get("kc"), prec, min_p) == "error" for e in diag.get("edits") or [])
    return round(n / diag["n_words"] * 100, 2)


@router.get("/progress")
def progress(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
             settings: dict = Depends(get_settings)):
    ui, crit = settings["ui"], load_criteria()
    model = cefr_model()
    essays = []
    for r in con.execute("SELECT * FROM essay WHERE user_id = ? ORDER BY id", (user,)).fetchall():
        scores = {c: r[c] for c in crit}
        cefr = None
        if model is not None:
            est = model.estimate(scores, r["text"], settings["analysis"]["cefr_interval_mass"])
            cefr = {k: est[k] for k in ("label", "low", "high")}
        essays.append({"id": r["id"], "created_at": r["created_at"], "kind": "checkpoint" if r["path_id"] else "first",
                       "word_count": r["word_count"], "scores": scores, "cefr": cefr,
                       "errors_per_100": _errors_per_100(load_diag(con, r["id"]), settings)})
    mastery = defaultdict(list)
    for h_ in history(con, user):
        mastery[h_["kc"]].append({"p": h_["p"], "at": h_["at"], "source": h_["source"]})
    attempts = con.execute("SELECT COUNT(*) FROM attempt WHERE user_id = ?", (user,)).fetchone()[0]
    days = {r[0] for r in con.execute(
        "SELECT substr(created_at, 1, 10) FROM attempt WHERE user_id = ? UNION "
        "SELECT substr(created_at, 1, 10) FROM essay WHERE user_id = ?", (user, user)) if r[0]}
    current, correct = get_mastery(con, user), correct_counts(con, user)
    reviewing = [r[0] for r in con.execute("SELECT kc FROM review_box WHERE user_id = ? ORDER BY kc", (user,))]
    return {"essays": essays, "mastery": dict(mastery), "profile": profile.get_profile(con, user),
            "labels": {kc: _label(kc, ui) for kc in current},
            "summary": {"attempts": attempts, "days_active": len(days),
                        "mastered": sorted((k for k, p in current.items() if is_mastered(p, correct.get(k, 0), settings)),
                                          key=lambda k: int(k[1:])),
                        "reviewing": reviewing},
            "vocab": vocab_progress(con, user, settings), "reading": reading_progress(con, user, settings),
            "talk": talk_progress(con, user, settings)}
