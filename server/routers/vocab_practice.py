"""Học từ vựng: nhóm NGSL theo cấp, thẻ ghi nhớ Leitner theo từ, lượt học chọn nghĩa / điền từ (BKT theo nhóm).

Câu hỏi không bao giờ kèm đáp án trước khi nộp. Lượt học của người khác → 404.
"""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from server.deps import get_con, get_settings, get_user
from server.locks import user_lock
from src.kb.store import get_word
from src.ui_labels import mastery_level
from src.vocab import cards
from src.vocab.examples import examples_for
from src.vocab.groups import build_groups, default_level, get_group
from src.vocab.items import card_meaning
from src.vocab.session import VocabSession, correct_words, get_group_mastery, group_status

router = APIRouter(prefix="/api/words")


class RateIn(BaseModel):
    word: str
    remembered: bool


class StartIn(BaseModel):
    group: str


class AnswerIn(BaseModel):
    answer: int | str | None = None


def _cfg(settings: dict) -> tuple[int, list[str]]:
    v = settings["vocab"]
    return int(v["group_size"]), v["levels"]


def _intervals(settings: dict) -> list[int]:
    return settings["personal"]["review"]["intervals_days"]


def _group_or_404(con, group_id: str, settings: dict) -> dict:
    g = get_group(con, group_id, *_cfg(settings))
    if g is None:
        raise HTTPException(404, "Không có nhóm từ này.")
    return g


def _card(con, w: dict, box: int | None) -> dict:
    ex = examples_for(con, w["word"])
    return {"word": w["word"], "pos": w["pos"], "meaning": card_meaning(w), "box": box,
            "example": {"sentence": ex[0]["sentence"], "reading_title": ex[0]["reading_title"]} if ex else None}


@router.get("/levels")
def levels(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
           settings: dict = Depends(get_settings)):
    size, lvls = _cfg(settings)
    groups, m, ok = build_groups(con, size, lvls), get_group_mastery(con, user), correct_words(con, user)
    done = {g["id"] for g in groups if group_status(con, user, g, settings, m, ok)["mastered"]}
    return {"default": default_level(con, user, settings["vocab"]),
            "levels": [{"level": lv, "groups": sum(1 for g in groups if g["level"] == lv),
                        "mastered": sum(1 for g in groups if g["level"] == lv and g["id"] in done),
                        "words": sum(len(g["words"]) for g in groups if g["level"] == lv)} for lv in lvls]}


@router.get("/groups")
def groups(level: str, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
           settings: dict = Depends(get_settings)):
    size, lvls = _cfg(settings)
    if level not in lvls:
        raise HTTPException(400, f"Cấp phải là một trong {', '.join(lvls)}.")
    m, ok = get_group_mastery(con, user), correct_words(con, user)
    out = []
    for g in build_groups(con, size, [level]):
        st = group_status(con, user, g, settings, m, ok)
        p = st["mastery"]
        out.append({"id": g["id"], "label": g["label"], "level": g["level"], "size": len(g["words"]),
                    "mastery": p, "mastered": st["mastered"], "correct_words": st["correct_words"],
                    "need_words": st["need_words"],
                    "level_label": mastery_level(p, settings["ui"]) if p is not None else None,
                    "new_words": len(cards.new_words(con, user, g["words"])),
                    "cards": len(cards.card_boxes(con, user, g["words"]))})
    return out


@router.get("/groups/{group_id}")
def group(group_id: str, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
          settings: dict = Depends(get_settings)):
    g = _group_or_404(con, group_id, settings)
    boxes = cards.card_boxes(con, user, g["words"])
    with_ex = {r[0] for r in con.execute(
        f"SELECT DISTINCT word FROM vocab_example WHERE word IN ({','.join('?' * len(g['words']))})", g["words"])}
    st = group_status(con, user, g, settings)
    p = st["mastery"]
    words = []
    for w in g["words"]:
        row = get_word(con, w)
        words.append({"word": w, "pos": row["pos"], "meaning": card_meaning(row), "box": boxes.get(w),
                      "has_example": w in with_ex})
    return {"id": g["id"], "label": g["label"], "level": g["level"], "mastery": p,
            "mastered": st["mastered"], "correct_words": st["correct_words"], "need_words": st["need_words"],
            "level_label": mastery_level(p, settings["ui"]) if p is not None else None, "words": words}


@router.get("/cards/new")
def cards_new(group: str, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
              settings: dict = Depends(get_settings)):
    g = _group_or_404(con, group, settings)
    return {"group": {"id": g["id"], "label": g["label"]},
            "cards": [_card(con, get_word(con, w), None) for w in cards.new_words(con, user, g["words"])]}


@router.get("/cards/due")
def cards_due(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
              settings: dict = Depends(get_settings)):
    words = cards.due_words(con, user, int(settings["vocab"]["max_due_cards"]))
    boxes = cards.card_boxes(con, user, words)
    out = [_card(con, w, boxes.get(w["word"])) for w in (get_word(con, x) for x in words) if w]
    return {"cards": out, "total_due": cards.count_due(con, user)}


@router.post("/cards/rate")
def cards_rate(body: RateIn, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
               settings: dict = Depends(get_settings)):
    if get_word(con, body.word) is None:
        raise HTTPException(404, "Không có từ này trong kho.")
    with user_lock(user):
        return cards.rate(con, user, body.word, body.remembered, _intervals(settings))


# --- lượt học ---------------------------------------------------------------------------------------------------------
def _state(con, s: VocabSession | None, settings: dict, done: VocabSession | None = None) -> dict:
    ui = settings["ui"]
    if s is None and done is None:
        return {"mode": "none", "session_id": None, "group": None, "question": None, "review": None,
                "progress": None, "summary": None}
    sess = s or done
    g = get_group(con, sess.group_id, *_cfg(settings))
    group_info = {"id": sess.group_id, "label": g["label"] if g else sess.group_id}
    base = {"session_id": sess.id, "group": group_info, "progress": {"step": sess.step, "k": sess.k},
            "question": None, "review": None, "summary": None}
    if s is None:
        sm = done.summary()
        for key in ("before", "after"):
            sm[f"level_{key}"] = mastery_level(sm[key], ui) if sm[key] is not None else None
        return {**base, "mode": "done", "summary": sm}
    fb = s.last_feedback()
    if fb:
        review = {**fb, "mastery": {"before": fb["before"], "after": fb["after"],
                                    "level_before": mastery_level(fb["before"], ui),
                                    "level_after": mastery_level(fb["after"], ui)},
                  "is_last": s.step + 1 >= s.k}
        return {**base, "mode": "review", "review": review,
                "progress": {"step": s.step + 1, "k": s.k}}        # số câu đã nộp, như QuizProgress hiểu
    cur = s.current()
    return {**base, "mode": "question", "question": {**cur["item"], "step": cur["step"]}}


def _own(con, user: str, sid: str, settings: dict) -> VocabSession:
    s = VocabSession.load(con, user, settings)
    if s is None or s.id != sid:
        raise HTTPException(404, "Không tìm thấy lượt học.")
    return s


@router.post("/sessions")
def start(body: StartIn, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
          settings: dict = Depends(get_settings)):
    g = _group_or_404(con, body.group, settings)
    with user_lock(user):
        return _state(con, VocabSession.start(con, user, g, settings), settings)


@router.get("/sessions/current")
def current(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
            settings: dict = Depends(get_settings)):
    return _state(con, VocabSession.load(con, user, settings), settings)


@router.post("/sessions/{sid}/submit")
def submit(sid: str, body: AnswerIn, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
           settings: dict = Depends(get_settings)):
    with user_lock(user):
        s = _own(con, user, sid, settings)
        s.submit(body.answer)
        return _state(con, s, settings)


@router.post("/sessions/{sid}/next")
def next_(sid: str, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
          settings: dict = Depends(get_settings)):
    with user_lock(user):
        s = _own(con, user, sid, settings)
        try:
            s.next()
        except ValueError as e:
            raise HTTPException(409, str(e))
        return _state(con, None, settings, done=s) if s.status == "done" else _state(con, s, settings)
