"""Bài viết: nộp (bài chẩn đoán đầu tiên hoặc bài kiểm tra cuối chặng), xem kết quả, lịch sử."""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from server.analysis import edit_context
from server.deps import get_bot, get_con, get_scorer, get_serve, get_settings, get_user
from server.essay_view import essay_kind, essay_result, scores_of
from server.corrections import MODES, corrected_text, corrections_view, load_decisions, reset_decisions, save_decisions
from server.locks import user_lock
from server.labels import kcs_by_code
from server.schemas import DecisionsIn, EssayIn, ExplainIn
from src import journey
from src.bkt.store import load_diag, save_diagnosis
from src.chat import store as chat_store
from src.chat import templates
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


def _view_or_409(con, row, settings) -> dict:
    view = corrections_view(con, row, load_diag(con, row["id"]), settings)
    if view is None:
        raise HTTPException(409, "Bài này chưa có chẩn đoán lỗi theo từng câu (cần máy phục vụ khi nộp bài).")
    return view


@router.put("/{essay_id}/decisions")
def put_decisions(essay_id: int, body: DecisionsIn, user: str = Depends(get_user),
                  con: sqlite3.Connection = Depends(get_con), settings: dict = Depends(get_settings)):
    """Lưu quyết định chấp nhận / bỏ qua (null = xóa) cho các chỉnh sửa của bài; trả bản đã sửa theo quyết định."""
    with user_lock(user):
        row = _row(con, essay_id, user)
        view = _view_or_409(con, row, settings)
        shown = {e["index"] for e in view["edits"]}
        idx = [d.index for d in body.decisions]
        if len(set(idx)) != len(idx) or any(i not in shown for i in idx):
            raise HTTPException(422, "Chỉ số chỉnh sửa không hợp lệ hoặc bị lặp.")
        save_decisions(con, essay_id, [(d.index, d.decision) for d in body.decisions], body.source)
        decisions = load_decisions(con, essay_id)
        return {"decisions": decisions, "corrected_text": corrected_text(row["text"], view, decisions)}


@router.post("/{essay_id}/decisions/reset")
def post_reset(essay_id: int, user: str = Depends(get_user), con: sqlite3.Connection = Depends(get_con)):
    with user_lock(user):
        _row(con, essay_id, user)
        reset_decisions(con, essay_id)
        return {"decisions": {}}


@router.get("/{essay_id}/corrected")
def get_corrected(essay_id: int, mode: str = "accepted", user: str = Depends(get_user),
                  con: sqlite3.Connection = Depends(get_con), settings: dict = Depends(get_settings)):
    if mode not in MODES:
        raise HTTPException(422, "mode phải là accepted, errors hoặc all.")
    row = _row(con, essay_id, user)
    view = _view_or_409(con, row, settings)
    return {"text": corrected_text(row["text"], view, load_decisions(con, essay_id), mode)}


@router.post("/{essay_id}/explain")
def post_explain(essay_id: int, body: ExplainIn, user: str = Depends(get_user),
                 con: sqlite3.Connection = Depends(get_con), settings: dict = Depends(get_settings),
                 bot=Depends(get_bot)):
    """Giải thích một lỗi đang hiển thị. Lời giải thích lưu lại (bảng chat, edit_index): bấm lại không gọi Qwen nữa."""
    with user_lock(user):
        row = _row(con, essay_id, user)
        view = _view_or_409(con, row, settings)
        edit = next((e for e in view["edits"] if e["index"] == body.index), None)
        if edit is None:
            raise HTTPException(422, "Chỉ số chỉnh sửa không hợp lệ.")
        saved = chat_store.edit_explanation(con, user, essay_id, body.index)
    if saved and (saved["source"] == "llm" or bot.llm is None):   # câu mẫu đã lưu: thử lại Qwen khi đã có máy
        return saved
    ctx = edit_context(row["text"], edit, kcs_by_code())
    try:                                                      # gọi Qwen ngoài khóa: không chặn thao tác khác
        text, source = bot.explain_essay(ctx)
    except Exception:                                         # trợ lý lỗi bất ngờ: câu mẫu
        text, source = templates.explain_essay(ctx), "template"
    with user_lock(user):
        saved = chat_store.edit_explanation(con, user, essay_id, body.index)
        if saved and source == "llm" and saved["source"] == "template":   # thay câu mẫu cũ bằng lời Qwen
            con.execute("DELETE FROM chat WHERE user_id = ? AND essay_id = ? AND edit_index = ?",
                        (user, essay_id, body.index))
            con.commit()
            saved = None
        if saved:                                             # hai lần bấm cùng lúc: giữ bản lưu trước
            return saved
        page = "rewrite" if essay_kind(row) == "checkpoint" else "diagnose"
        chat_store.add_message(con, user, page, "assistant", "explain", text, source=source, essay_id=essay_id,
                               edit_index=body.index)
    return {"text": text, "source": source}
