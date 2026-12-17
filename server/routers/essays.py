"""Bài viết: nộp (bài chẩn đoán đầu tiên hoặc bài kiểm tra cuối chặng), xem kết quả, lịch sử."""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from server.deps import get_con, get_scorer, get_serve, get_settings, get_user
from server.essay_view import essay_kind, essay_result, scores_of
from server.locks import user_lock
from server.schemas import EssayIn
from src import journey
from src.bkt.store import save_diagnosis
from src.diagnosis.service import diagnose_essay

router = APIRouter(prefix="/api/essays")


def _row(con, essay_id: int, user: str):
    row = con.execute("SELECT * FROM essay WHERE id = ? AND user_id = ?", (essay_id, user)).fetchone()
    if row is None:
        raise HTTPException(404, "Không tìm thấy bài viết này trong hồ sơ của bạn.")
    return row


@router.post("", status_code=201)
def submit_essay(body: EssayIn, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
                 settings: dict = Depends(get_settings), serve=Depends(get_serve), scorer=Depends(get_scorer)):
    with user_lock(user):               # nộp lại khi lần trước đang chấm: lần sau chờ rồi nhận 409
        return _submit_essay(body, user, con, settings, serve, scorer)


def _submit_essay(body, user, con, settings, serve, scorer):
    ui = settings["ui"]
    n = len(body.text.split())
    if n < ui["essay_min_words"]:
        raise HTTPException(422, f"Bài viết cần ít nhất {ui['essay_min_words']} từ (hiện có {n} từ).")
    if n > ui["essay_hard_max_words"]:
        raise HTTPException(422, f"Bài viết quá dài: tối đa {ui['essay_hard_max_words']} từ (hiện có {n} từ). "
                                 f"Ứng dụng được thiết kế cho đoạn {ui['essay_min_words']}–{ui['essay_max_words']} từ.")
    ph = journey.phase(con, user)
    has_stage = con.execute("SELECT 1 FROM path WHERE user_id = ? LIMIT 1", (user,)).fetchone() is not None
    if ph in ("practice", "reviewing"):
        raise HTTPException(409, "Đang trong chặng, hãy làm xong các bài luyện trước khi viết bài kiểm tra.")
    if ph == "ready" and has_stage:
        raise HTTPException(409, "Bạn đã viết bài kiểm tra của chặng này; hãy bắt đầu chặng mới.")

    errors = []
    scores = None
    serve_ok = serve is not None
    if serve:
        try:
            scores = serve.scorer.score(body.text)
        except Exception as e:                                     # máy phục vụ tắt/timeout: chấm trên máy này
            errors.append(f"Máy phục vụ không chấm được ({e}); đã chấm bằng DeBERTa trên máy này.")
            serve_ok = False                                       # máy đã hỏng: không chờ thêm lần chẩn đoán
    if scores is None:
        scores = scorer.score(body.text)
    diag = None
    if serve_ok:
        try:
            diag = diagnose_essay(body.text, scores, serve.corrector, settings)
        except Exception as e:
            errors.append(f"Không tìm được lỗi theo từng kỹ năng ({e}); kết quả chỉ dựa trên điểm.")

    if ph == "checkpoint_due":
        try:
            eid = journey.save_checkpoint(con, user, body.text, scores, body.prompt, diag=diag)
        except (ValueError, sqlite3.IntegrityError):
            raise HTTPException(409, "Bài kiểm tra của chặng này đã được lưu (có thể từ lần nộp trước). "
                                     "Hãy xem kết quả ở mục Bài đã viết.")
    else:
        eid, _ = save_diagnosis(con, user, body.text, scores, prompt=body.prompt,
                                mastery=diag["mastery"] if diag else None, diag=diag)
    return essay_result(con, _row(con, eid, user), settings, serve_error=" ".join(errors) or None)


@router.get("")
def list_essays(user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con)):
    rows = con.execute("SELECT * FROM essay WHERE user_id = ? ORDER BY id", (user,)).fetchall()
    return [{"id": r["id"], "round": r["round"], "prompt": r["prompt"], "word_count": r["word_count"],
             "created_at": r["created_at"], "scores": scores_of(r), "kind": essay_kind(r)} for r in rows]


@router.get("/{essay_id}")
def get_essay(essay_id: int, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con),
              settings: dict = Depends(get_settings)):
    return essay_result(con, _row(con, essay_id, user), settings)
